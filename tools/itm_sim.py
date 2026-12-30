# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.1.3", "scipy==1.14.1"]
# ///
"""What a scanout-side per-channel PQ curve does when used as inverse tone mapping.

Pipeline modelled: 8-bit sRGB -> linear BT.709 (white = 80 nits, Windows piecewise sRGB)
-> [optional MHC2 matrix] -> linear BT.2020 -> PQ -> 1D LUT per channel -> PQ on the wire.
Reference: the same curve driven by luminance and applied equally to R, G and B (hue-preserving).
"""
import numpy as np
from scipy.optimize import minimize_scalar

W = 80.0
m1, m2, c1, c2, c3 = 2610/16384, 2523/32, 3424/4096, 2413/128, 2392/128
def pq_enc(n):
    y = np.power(np.clip(n, 0, 10000)/10000, m1)
    return np.power((c1 + c2*y)/(1 + c3*y), m2)
def pq_dec(v):
    p = np.power(np.clip(v, 0, 1), 1/m2)
    return 10000*np.power(np.maximum(p - c1, 0)/(c2 - c3*p), 1/m1)
def srgb_dec(s):
    s = np.asarray(s, float)
    return np.where(s <= 0.04045, s/12.92, ((s + 0.055)/1.055)**2.4)

M709_2020 = np.array([[0.627404, 0.329283, 0.043313], [0.069097, 0.919540, 0.011362], [0.016391, 0.088013, 0.895595]])
Y2020 = np.array([0.2627, 0.6780, 0.0593])
M2020_LMS = np.array([[1688, 2146, 262], [683, 2951, 462], [99, 309, 3688]])/4096
LMS_ICTCP = np.array([[2048, 2048, 0], [6610, -13613, 7003], [17933, -17390, -543]])/4096
def ictcp(rgb2020_nits):
    return (LMS_ICTCP @ pq_enc((M2020_LMS @ rgb2020_nits.T)).reshape(3, -1)).T

def curve(n, peak, k=1.0):
    """gain grows exponentially with level: 80 nits -> peak, shadows untouched"""
    x = np.clip(n/W, 0, 1)
    return W*x*(peak/W)**(x**k)

def per_channel(rgb709_lin, peak, desat=0.0):
    r = (M709_2020 @ rgb709_lin.T).T
    y = (r @ Y2020)[:, None]
    r = np.clip(r + desat*(y - r), 0, 1)          # what the MHC2 matrix could do before the curve
    return curve(r*W, peak)

def hue_preserving(rgb709_lin, peak):
    r = (M709_2020 @ rgb709_lin.T).T
    y = (r @ Y2020)[:, None]
    return r*W*(peak/W)**y

print("== curve, nits in -> nits out")
codes = np.array([32, 64, 96, 128, 160, 192, 224, 240, 255])
lin = srgb_dec(codes/255)*W
print("8-bit code ", *[f"{c:7d}" for c in codes]); print("now (nits) ", *[f"{v:7.1f}" for v in lin])
for P in (500, 1000, 1800):
    print(f"peak {P:5d} ", *[f"{v:7.1f}" for v in curve(lin, P)])

print("\n== ramp deviation from identity (Windows default limit is 128 of 256)")
v = np.linspace(0, 1, 256)
for P in (500, 1000, 1800, 4000, 10000):
    out = pq_enc(curve(pq_dec(v), P)); print(f"peak {P:5d}: max deviation {np.max(np.abs(out - v))*256:5.1f}/256")

print("\n== 256-entry ramp vs exact curve, SDR range, error in 12-bit PQ codes")
fine = np.linspace(0, pq_enc(np.array(W)), 20001)
for P in (500, 1000, 1800):
    for n in (256, 4096):
        g = np.linspace(0, 1, n); lut = pq_enc(curve(pq_dec(g), P))
        kink = pq_enc(np.array(W)); i = int(np.floor(kink*(n-1)))
        t = kink*(n-1) - i                         # overshoot the entry above white so white lands on peak
        lut[i+1] = lut[i] + (pq_enc(np.array(float(P))) - lut[i])/t
        err = np.interp(fine, g, lut) - pq_enc(curve(pq_dec(fine), P))
        print(f"peak {P:5d}, {n:4d} entries: max {np.max(np.abs(err))*4095:5.2f}, white lands at {pq_dec(np.interp(kink, g, lut)):.0f} nits")

print("\n== step between neighbouring 8-bit greys, in 10-bit PQ codes (banding)")
allc = srgb_dec(np.arange(256)/255)*W
rng = {"dark 16-64": (16, 64), "mid 64-160": (64, 160), "bright 160-230": (160, 230), "top 230-255": (230, 255)}
for name, P in (("now", None), ("500", 500), ("1000", 1000), ("1800", 1800)):
    q = pq_enc(allc if P is None else curve(allc, P))*1023; d = np.diff(q)
    print(f"{name:>5}:", "  ".join(f"{k} {d[a:b].mean():4.1f}" for k, (a, b) in rng.items()))

cc = {"dark skin": (115, 82, 68), "light skin": (194, 150, 130), "bright skin": (235, 190, 165), "blue sky": (98, 122, 157),
      "bright sky": (150, 195, 240), "foliage": (87, 108, 67), "orange": (214, 126, 44), "sunset": (255, 170, 80),
      "red": (175, 54, 60), "pure red": (255, 0, 0), "pure green": (0, 255, 0), "pure blue": (0, 0, 255),
      "yellow": (231, 199, 31), "cyan": (8, 133, 161), "magenta": (187, 86, 149), "purple": (94, 60, 108)}
names = list(cc); rgb = srgb_dec(np.array([cc[n] for n in names])/255)

def stats(P, desat):
    a, b = per_channel(rgb, P, desat), hue_preserving(rgb, P)
    ia, ib = ictcp(a), ictcp(b)
    ha, hb = np.degrees(np.arctan2(ia[:, 2], ia[:, 1])), np.degrees(np.arctan2(ib[:, 2], ib[:, 1]))
    dh = (ha - hb + 180) % 360 - 180
    ca, cb = np.hypot(ia[:, 1], ia[:, 2]), np.hypot(ib[:, 1], ib[:, 2])
    de = 720*np.sqrt((ia[:, 0]-ib[:, 0])**2 + 0.25*(ia[:, 1]-ib[:, 1])**2 + (ia[:, 2]-ib[:, 2])**2)
    return a, b, dh, ca/cb, de

for P in (500, 1000, 1800):
    best = minimize_scalar(lambda d: np.mean(stats(P, d)[4][:9]), bounds=(0, 0.6), method="bounded").x
    print(f"\n== colour vs hue-preserving ITM, peak {P}  (best fixed desaturation matrix = {best:.2f})")
    a, b, dh, cr, de = stats(P, 0); a2, b2, dh2, cr2, de2 = stats(P, best)
    print(f"{'':12s} {'luminance':>17s} | plain curve: hue  chroma  dE_ITP | with matrix: hue  chroma  dE_ITP")
    for i, n in enumerate(names):
        print(f"{n:12s} {a[i]@Y2020:7.0f} /{b[i]@Y2020:7.0f} | {dh[i]:+16.1f}  {cr[i]:6.2f}  {de[i]:6.0f} | {dh2[i]:+16.1f}  {cr2[i]:6.2f}  {de2[i]:6.0f}")
    print(f"{'mean':12s} {'':17s} | {np.mean(np.abs(dh)):16.1f}  {np.mean(cr):6.2f}  {np.mean(de):6.0f} | {np.mean(np.abs(dh2)):16.1f}  {np.mean(cr2):6.2f}  {np.mean(de2):6.0f}")
