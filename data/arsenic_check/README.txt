ARSENIC UNDER THE NMOS GATE - data behind one paragraph of IEEE Access manuscript Access-2026-57970
Made 20 December 2026 from /home/student/Documents/tcad/revision_R1 (read only; no new simulations).

FILES
arsenic_runs.csv             one row per NMOS run (454)
missing_or_failed_runs.csv   runs left out, with the reason
data.zip                     data/<run>/ with result.json and cut_*.txt, copied unchanged; unzip it here first
arsenic_analysis.py          run "python3 arsenic_analysis.py" here to rebuild the table (standard library only)

METHOD (same as the original analysis)
- File: cut_Arsenic_y0.0.txt, a vertical cut at the gate centre (y = 0). Only rows marked Silicon are used; gate and oxide are left out.
- The depth column is in micrometres: silicon runs from about 0 to 1.0, and the process grid is defined to 1.0 um. 1 um = 1e-4 cm.
- Arsenic dose = trapezoid integral of concentration over depth, in cm^-2. A log-linear integral gives 4.46e12 instead of 4.53e12 for the final NMOS.
- n-type depth: where NetActive > 0, linear interpolation of the sign change, measured from the silicon surface.
- Errors come from result.json: relative error for Vth and Ion, decades for Ioff, against the GPDK045 targets.
- Calibration limits: Vth 15 %, Ion 30 %, Ioff 2 decades.
- Strict limits: Vth 5 %, Ion 15 %, Ioff 0.5 decade (scripts/closed_loop.py, line 11).

WHICH RUNS
Final NMOS: runs/F_n_2.85e+18_x0.25.  80 nm gate: runs/common_nmos80_rta900_2.5e+18 and runs/common_nmos80_rta900_3e+18.
The count in the paper uses the runs/ folder and runs with an extracted Vth: 387 (46 below 1e12, 341 above).
61 more runs in runs/ have no extractable Vth and 6 belong to an aborted first attempt (aborted_llm_run1). None of these 67 is below 1e12.
Copies in GitHub_Upload and repository_share were not searched, so nothing is counted from them.

MISSING OR FAILED (1)
runs/ox_2: oxidation 2 min, 18 nm gate, 10 keV. It has curves and cut files but no result.json, so it has no recorded metrics or errors.
Its arsenic dose is 1.41e12, above the 1e12 limit, so it would not change the count of 46.

NOTES
- No run lies close to the 1e12 limit: the largest dose below it is 1.0e11 and the smallest above it is 2.6e12 (ox_2 aside).
- The 80 nm runs used a vertical mesh scale of 0.5, the final NMOS 0.25. For the 18 nm device this change moves Vth by about 15 mV.
- The 80 nm gate runs also differ from the final NMOS in channel doping (2.5e18 and 3.0e18 against 2.85e18), as the paper states.
