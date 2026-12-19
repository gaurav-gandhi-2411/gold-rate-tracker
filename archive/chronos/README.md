# Archived Chronos-Bolt-Tiny research code

Retired 2026-12-18 (ADR 084): at h=5 the model was less accurate than a no-change forecast and below a coin
flip on direction. Nothing live imports anything here. The code is kept so the ADRs that cite it stay
reproducible.

| file | what it was | ADRs that depend on it |
|---|---|---|
| `chronos_forecast.py` | the live probe/forecaster (`amazon/chronos-bolt-tiny@a0e552de`), was `ml/chronos_forecast.py` | 012, 019, 020, 084 |
| `chronos_model.py` | quantile forecasts on the log-price series for range research, was `ml/range_forecast/chronos_model.py` | the R1 range-forecast research |
| `horizon_sweep.py`, `run_phi7c.py` | the Phi7c horizon sweep, were `ml/experiments/horizon_sweep.py` and `scripts/run_phi7c.py` | the Phi7 results |
| `analysis_range_forecast.py` | R1 shadow range research (the `analysis.yml` option `range_forecast` was removed with this move), was `scripts/analysis_range_forecast.py` | the R1 range-forecast research |
| `test_chronos_forecast.py`, `test_phi7_horizon_sweep.py` | their tests (mocked, no download) | |

CI does not collect this directory (`testpaths = tests`).

## Re-running

From the repo root, in a throwaway venv (never a global one):

```
python -m venv %TEMP%\chronos-venv
%TEMP%\chronos-venv\Scripts\python -m pip install -r archive/chronos/requirements.txt
set PYTHONPATH=.
%TEMP%\chronos-venv\Scripts\python -m pytest archive/chronos
%TEMP%\chronos-venv\Scripts\python -m archive.chronos.chronos_forecast --probe
%TEMP%\chronos-venv\Scripts\python -m archive.chronos.run_phi7c
```

`requirements.txt` pins the exact versions the production lock held when the model was retired. The probe
and the sweeps download the checkpoint from Hugging Face. The analysis script runs as
`python -m archive.chronos.analysis_range_forecast --list-shards` (then `--shard`, `--aggregate`) and
needs the decrypted data files.
