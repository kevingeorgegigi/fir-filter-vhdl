# Makefile for the FIR filter project.
# Usage:
#   make coeffs   - regenerate fir_coeffs_pkg.vhd from the Python filter design
#   make sim      - analyze + elaborate + run the GHDL testbench
#   make verify   - full flow: coeffs -> sim -> numeric comparison -> plot
#   make clean    - remove GHDL work library and generated outputs

GHDL = ghdl
STD  = --std=08

.PHONY: coeffs sim verify clean

coeffs:
	python3 scripts/gen_coeffs.py

sim:
	$(GHDL) -a $(STD) src/fir_coeffs_pkg.vhd
	$(GHDL) -a $(STD) src/fir_filter.vhd
	$(GHDL) -a $(STD) tb/fir_filter_tb.vhd
	$(GHDL) -e $(STD) fir_filter_tb
	$(GHDL) -r $(STD) fir_filter_tb

verify: coeffs
	python3 scripts/verify.py

clean:
	rm -f *.o *.cf work-obj*.cf fir_filter_tb
	rm -f sim/stimulus.txt sim/response.txt
