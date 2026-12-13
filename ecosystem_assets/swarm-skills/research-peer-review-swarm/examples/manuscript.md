# Robust Linear Regression Under Response Contamination

## Method
We compare Huber regression [@huber1964] against ordinary least squares (OLS) and ridge regression [@hoerl1970] across Gaussian and heavy-tailed noise regimes.

## Key Results
Under 15% response contamination across 30 random seeds, fixed-threshold Huber regression achieves a clean-test RMSE of 1.7707, compared with 3.5990 for OLS and 3.5812 for ridge regression (a 50.8% reduction in mean test RMSE relative to OLS).
