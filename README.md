# FIR Digital Filter — VHDL

A parameterized, pipelined FIR (Finite Impulse Response) low-pass filter written in
synthesizable VHDL, with a Python-based coefficient generator and a numerically
verified GHDL testbench.

This is a signal-processing building block of the kind used in audio DSP chains,
software-defined radio front ends, and sensor filtering pipelines — a good,
self-contained project to demonstrate RTL design, fixed-point arithmetic, and
verification methodology.

## What it does

The filter implements the standard FIR difference equation

```
y[n] = sum_{k=0}^{N-1} h[k] * x[n-k]
```

as a direct-form structure: an N-tap shift register feeds an N-input multiply-
accumulate (MAC) tree, and the accumulated sum is rescaled and saturated back
to the input's bit width. It streams one sample per clock on a simple
valid-gated interface (`in_valid` / `out_valid`), so it drops into any larger
design (e.g. behind an audio ADC or a channel decimator) without modification.

Default configuration: 31-tap low-pass filter, 4 kHz cutoff at a 48 kHz sample
rate, 16-bit signed samples and coefficients — but every one of those is a
generic/parameter, changeable from the Python script without touching the RTL.

## Project layout

```
src/
  fir_coeffs_pkg.vhd   - auto-generated coefficient package (see scripts/gen_coeffs.py)
  fir_filter.vhd        - the FIR core (entity fir_filter, architecture rtl)
tb/
  fir_filter_tb.vhd     - GHDL testbench: streams a stimulus file, logs the response
scripts/
  gen_coeffs.py          - designs the filter (SciPy, windowed-sinc/Hamming),
                            quantizes to fixed point, emits the VHDL package
  verify.py               - generates a two-tone test stimulus, runs GHDL,
                            compares RTL output against a NumPy fixed-point
                            reference model bit-for-bit, plots the result
sim/
  stimulus.txt, response.txt, filter_params.txt, ref_taps_*.npy  (generated)
docs/
  fir_verification.png  - the verification plot produced by verify.py
```

## How the fixed-point math works

Samples are signed integers (`DATA_WIDTH` bits, default 16, representing the
audio/sensor sample). Coefficients are signed integers in Q1.15 format
(`COEFF_WIDTH` bits, all fractional, magnitude < 1) — so a coefficient value
of 1.0 would be represented as 32767. Each tap's product is `DATA_WIDTH +
COEFF_WIDTH` bits wide; the accumulator adds `NUM_TAPS` such products with
guard bits to prevent overflow, then the result is shifted right by
`COEFF_WIDTH - 1` bits to undo the coefficient scaling, and finally saturated
back down to `DATA_WIDTH` bits.

`scripts/gen_coeffs.py` designs the same filter in floating point with
`scipy.signal.firwin`, quantizes the taps the same way the RTL expects them,
and writes them into `src/fir_coeffs_pkg.vhd` as VHDL constants — so the RTL
never hand-codes a coefficient; it's always regenerated from the filter
design.

## Verification methodology

`scripts/verify.py` is the whole test flow in one script:

1. **Stimulus generation** — a two-tone test signal: a 500 Hz tone (inside
   the passband, should come through mostly unattenuated) mixed with a
   12 kHz tone (in the stopband, should be knocked down by the filter).
2. **RTL simulation** — GHDL analyzes and elaborates `fir_filter_tb`, which
   streams every stimulus sample into the DUT one per clock and logs every
   valid output sample to `sim/response.txt`.
3. **Independent reference model** — NumPy convolves the stimulus against
   the *same quantized integer taps* the RTL uses (not the floating-point
   design values), applies the identical right-shift/saturate rescaling, and
   accounts for the design's fixed one-cycle pipeline latency between the
   shift-register load and the MAC read.
4. **Bit-exact comparison** — RTL output vs. reference model, sample by
   sample. Current result: **0 LSB error across all 400 test samples.**
5. **Plot** — `docs/fir_verification.png` shows the raw two-tone input next
   to the filtered output, an overlay of RTL vs. reference confirming the
   exact match, and the filter's designed frequency response with the two
   test-tone frequencies and the cutoff marked, so you can see *why* the
   output looks the way it does, not just that the numbers matched.

This bit-exact-against-an-independent-model approach is the same kind of
methodology used in production RTL verification (compare the design under
test against a golden reference model, not just "does it look right"), scaled
down to a single Python script instead of a full UVM environment.

## Building and running

Requires GHDL (open-source VHDL simulator) and Python 3 with `numpy`,
`scipy`, and `matplotlib`.

```bash
# Full flow: design filter -> generate coefficients -> simulate -> verify -> plot
make verify

# Or step by step:
make coeffs   # regenerate src/fir_coeffs_pkg.vhd from scripts/gen_coeffs.py
make sim      # analyze, elaborate, and run the GHDL testbench
python3 scripts/verify.py   # numeric comparison + plot (also reruns sim)

make clean    # remove GHDL work library and generated sim files
```

## Taking it to real hardware

The RTL is written to be synthesizable as-is in Vivado or Quartus — it avoids
GHDL-only constructs. To try it on an FPGA dev board (e.g. a Digilent Basys 3
or a DE10-Lite):

1. Add `src/fir_coeffs_pkg.vhd` and `src/fir_filter.vhd` to a new project.
2. Wrap `fir_filter` with a clock divider or an audio codec interface (I2S/
   PDM depending on the board) so `in_valid`/`din` come from real ADC samples.
3. Re-run `scripts/gen_coeffs.py` with the board's actual audio sample rate
   in `FS` before synthesizing, so the cutoff frequency lands where you want
   it.
4. For an audio demo, feed the output to the board's DAC/PWM audio out and
   listen to a low-pass-filtered signal live — a nice thing to film for a
   portfolio video.

## Resume bullet points

Some ways to phrase this project for a resume/portfolio, adjust to taste:

- Designed and verified a parameterized, pipelined FIR low-pass filter in
  VHDL with fixed-point (Q1.15) arithmetic, targeting FPGA synthesis
  (Vivado/Quartus-compatible RTL).
- Built a Python-based coefficient generation flow (SciPy windowed-sinc
  design + fixed-point quantization) that auto-generates the VHDL
  coefficient package, keeping filter design and RTL implementation
  decoupled and regenerable.
- Wrote a GHDL-based self-checking testbench and a NumPy golden reference
  model; verified the RTL output bit-exactly (0 LSB error) against the
  reference across a two-tone test signal, including pipeline-latency
  alignment.
- Produced frequency-response and time-domain verification plots to
  visually confirm passband/stopband behavior against the filter's
  intended design specification.
