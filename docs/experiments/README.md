# XAMI Experiment Registry

Every experiment must have a unique ID and a committed configuration before evaluation.

## Required experiment record
- Experiment ID and date
- Research question / hypothesis
- Dataset name, provider, date range, checksum and licence notes
- Instrument definition and quote fields
- Feature definitions and exact availability timestamps
- Label/target definition and horizon
- Train, validation, test and walk-forward boundaries
- Baseline(s)
- Model/strategy version and configuration
- Execution-cost assumptions: spread, commission, slippage, latency, financing and fill rules
- Metrics: net expectancy, profit factor, max drawdown, tail loss, turnover, exposure, trade count, calibration and uncertainty
- Results, confidence intervals and subgroup/regime analysis
- Ablations and failure cases
- Limitations, leakage checks and reproducibility instructions
- Decision: reject, revise, or proceed to next research stage

Do not publish only the best run. Record failed experiments and avoid tuning against the final holdout set.
