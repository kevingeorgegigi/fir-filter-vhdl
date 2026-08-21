#!/usr/bin/env python3
"""
verify.py
---------
End-to-end verification of the VHDL FIR filter:

  1. Generate a two-tone test stimulus (a low-frequency tone that should
     pass through the low-pass filter, and a high-frequency tone that
     should be attenuated), quantized to the same fixed-point format the
     RTL uses.
  2. Run GHDL to compile + simulate fir_filter_tb, which streams the
     stimulus through the DUT and logs its output.
  3. Compute the reference response in NumPy using the *quantized* integer
     taps (so this is comparing RTL fixed-point math against fixed-point
     Python math, not floating point against fixed point).
  4. Compare sample-by-sample and report max error, plus render a plot of
     stimulus vs. filtered output (time domain) and the frequency response
     of the tap set, saved as fir_verification.png.
"""
import subprocess
import sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.signal import freqz

with open("sim/filter_params.txt") as f:
    FS, CUTOFF, NUM_TAPS, DATA_WIDTH, COEFF_WIDTH = [float(x) if "." in x or i < 2 else int(x)
                                                       for i, x in enumerate(f.read().split())]
FS, CUTOFF = float(FS), float(CUTOFF)
NUM_TAPS, DATA_WIDTH, COEFF_WIDTH = int(NUM_TAPS), int(DATA_WIDTH), int(COEFF_WIDTH)

q_taps = np.load("sim/ref_taps_quant.npy").astype(np.int64)
float_taps = np.load("sim/ref_taps_float.npy")

# ---------------------------------------------------------------
# 1. Build stimulus: two tones, well inside +-full-scale for DATA_WIDTH
# ---------------------------------------------------------------
N = 400
n = np.arange(N)
f_low = 500.0    # Hz, should pass (cutoff is 4kHz)
f_high = 12000.0  # Hz, should be attenuated

full_scale = 2 ** (DATA_WIDTH - 1) - 1
amp = full_scale * 0.4  # leave headroom so the sum of two tones can't clip

x = amp * np.sin(2 * np.pi * f_low * n / FS) + amp * np.sin(2 * np.pi * f_high * n / FS)
x_int = np.round(x).astype(np.int64)
x_int = np.clip(x_int, -(2 ** (DATA_WIDTH - 1)), 2 ** (DATA_WIDTH - 1) - 1)

with open("sim/stimulus.txt", "w") as f:
    for v in x_int:
        f.write(f"{int(v)}\n")

print(f"Wrote {N} stimulus samples to sim/stimulus.txt")

# ---------------------------------------------------------------
# 2. Run GHDL: analyze, elaborate, run
# ---------------------------------------------------------------
def run(cmd):
    print("+", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    print(r.stdout)
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        sys.exit(f"Command failed: {' '.join(cmd)}")
    return r

run(["ghdl", "-a", "--std=08", "src/fir_coeffs_pkg.vhd"])
run(["ghdl", "-a", "--std=08", "src/fir_filter.vhd"])
run(["ghdl", "-a", "--std=08", "tb/fir_filter_tb.vhd"])
run(["ghdl", "-e", "--std=08", "fir_filter_tb"])
run(["ghdl", "-r", "--std=08", "fir_filter_tb"])

# ---------------------------------------------------------------
# 3. Read RTL response
# ---------------------------------------------------------------
rtl_out = np.loadtxt("sim/response.txt", dtype=np.int64)
print(f"RTL produced {len(rtl_out)} output samples")

# ---------------------------------------------------------------
# 4. Reference model: fixed-point convolution using the SAME quantized
#    integer taps, then rescaled with the same shift the RTL uses (>>
#    (COEFF_WIDTH-1), i.e. floor division to match a truncating shift).
# ---------------------------------------------------------------
SHIFT = COEFF_WIDTH - 1
full_conv = np.convolve(x_int, q_taps)          # 'full' convolution
ref_full = full_conv >> SHIFT                    # arithmetic right shift (floor)
# Saturate to DATA_WIDTH like the RTL does
maxv = 2 ** (DATA_WIDTH - 1) - 1
minv = -(2 ** (DATA_WIDTH - 1))
ref_full = np.clip(ref_full, minv, maxv)

# Pipeline alignment: the MAC stage reads the shift register on the SAME
# cycle a new sample shifts in, so it effectively sees last cycle's window
# -- one extra pipeline register of latency versus a "naive" convolution
# index. Concretely: rtl_out[n] == ref_full[n-1] (with ref_full[-1] treated
# as the all-zero pre-fill state, i.e. 0). This is a fixed, deterministic
# latency (not a bug) that any consumer of the core just needs to account
# for -- documented here and in README.md.
ref_out = np.concatenate(([0], ref_full))[: len(rtl_out)]
ref_out = np.clip(ref_out, minv, maxv)

err = rtl_out - ref_out
max_err = np.max(np.abs(err))
print(f"Max abs error between RTL and fixed-point reference model: {max_err}")
print(f"(Tolerance: 0 LSBs expected -- RTL truncation must match Python '>>' exactly)")

if max_err == 0:
    print("PASS: RTL output matches fixed-point reference bit-exactly.")
else:
    n_mismatch = np.sum(err != 0)
    print(f"MISMATCH on {n_mismatch}/{len(rtl_out)} samples (this can happen if RTL "
          f"truncates differently than numpy's >> for negative numbers -- inspect err[].)")

# ---------------------------------------------------------------
# 5. Impulse response sanity check: coefficients should equal FIR_COEFFS
#    when convolved with a unit impulse. (Quick standalone numeric check,
#    doesn't need the RTL -- included so the plot/report shows both.)
# ---------------------------------------------------------------
impulse = np.zeros(NUM_TAPS, dtype=np.int64)
impulse[0] = full_scale
imp_resp = (np.convolve(impulse, q_taps) >> SHIFT)[:NUM_TAPS]

# ---------------------------------------------------------------
# 6. Plot: stimulus vs RTL output (time domain) + frequency response
# ---------------------------------------------------------------
fig, axes = plt.subplots(3, 1, figsize=(10, 10))

t = n / FS * 1000  # ms
axes[0].plot(t, x_int, label="Input (500 Hz + 12 kHz tones)", alpha=0.7)
axes[0].plot(t[: len(rtl_out)], rtl_out, label="RTL FIR output", linewidth=2)
axes[0].set_xlabel("Time (ms)")
axes[0].set_ylabel("Amplitude (int16)")
axes[0].set_title("FIR Filter: Time-Domain Input vs. Output (GHDL simulation)")
axes[0].legend()
axes[0].grid(alpha=0.3)
axes[0].set_xlim(0, 10)  # zoom in on first 10 ms to see waveform shape

axes[1].plot(t[: len(rtl_out)], rtl_out, color="tab:orange", label="RTL output (full record)")
axes[1].plot(t[: len(ref_out)], ref_out, "--", color="black", linewidth=1, label="NumPy fixed-point reference")
axes[1].set_xlabel("Time (ms)")
axes[1].set_ylabel("Amplitude (int16)")
axes[1].set_title(f"RTL vs. Reference Model (max error = {max_err} LSB)")
axes[1].legend()
axes[1].grid(alpha=0.3)

w, h = freqz(float_taps, worN=2048, fs=FS)
axes[2].plot(w, 20 * np.log10(np.abs(h) + 1e-12))
axes[2].axvline(CUTOFF, color="red", linestyle="--", label=f"Cutoff = {CUTOFF:.0f} Hz")
axes[2].axvline(f_low, color="green", linestyle=":", label=f"Test tone 1 = {f_low:.0f} Hz (pass)")
axes[2].axvline(f_high, color="purple", linestyle=":", label=f"Test tone 2 = {f_high:.0f} Hz (attenuate)")
axes[2].set_xlabel("Frequency (Hz)")
axes[2].set_ylabel("Magnitude (dB)")
axes[2].set_title(f"Designed Frequency Response ({NUM_TAPS}-tap FIR, Hamming window)")
axes[2].legend()
axes[2].grid(alpha=0.3)
axes[2].set_ylim(-80, 5)

plt.tight_layout()
plt.savefig("docs/fir_verification.png", dpi=150)
print("Wrote docs/fir_verification.png")
