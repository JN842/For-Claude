# S50 futures hedge: real continuous contract vs proxy (yield@A ≥3%, A_rule → X−1)

Costs per leg on notional: stock/ETF 0.20% round trip, S50F 0.06%; SBL 3% p.a. on stock/ETF shorts only; long funded at the BOT policy rate.

## Roll gap in the continuous series (close of expiry − 1, vs SET50 TR − r·dt)

|   quarter |   count |   mean |   std |
|----------:|--------:|-------:|------:|
|         3 |      10 |  -0.69 |  0.43 |
|         6 |      10 |  -0.24 |  0.41 |
|         9 |      10 |   0.07 |  0.37 |
|        12 |      10 |  -0.12 |  0.73 |


## Real vs proxy futures leg on the same trades

n = 236, corr = 0.987, mean real − proxy = -0.082%, tracking SD = 0.63% per trade; trades crossing a roll day: 4


## A. Real-futures sample only (entry 2017-04 onwards, same events for every row)

| hedge                | short                |   n |   gross% |   sd% |   t_cl |   net% |   net t_cl |   net win% |   beta to market |
|:---------------------|:---------------------|----:|---------:|------:|-------:|-------:|-----------:|-----------:|-----------------:|
| long_only            | 0                    | 236 |     1.17 |  5.02 |   2.77 |   0.97 |       2.3  |      56.36 |             0.84 |
| sector_top1          | 1 stock              | 211 |     0.98 |  3.77 |   3.51 |   0.66 |       2.37 |      55.92 |             0.36 |
| sector_top2          | ≤2 stocks            | 211 |     0.85 |  3.6  |   2.95 |   0.5  |       1.74 |      54.03 |             0.29 |
| tdex                 | TDEX (SBL)           | 236 |     1    |  4.41 |   2.89 |   0.58 |       1.68 |      50.85 |             0.11 |
| s50f_syn             | S50F proxy           | 236 |     1.03 |  4.41 |   2.98 |   0.78 |       2.26 |      55.08 |             0.11 |
| s50f                 | S50F real            | 236 |     1.11 |  4.33 |   3.33 |   0.87 |       2.6  |      57.63 |             0.12 |
| sector_top1+tdex     | 1 stock + TDEX       | 236 |     0.87 |  3.76 |   3.24 |   0.44 |       1.62 |      53.39 |             0.04 |
| sector_top1+s50f_syn | 1 stock + S50F proxy | 236 |     0.89 |  3.76 |   3.31 |   0.57 |       2.14 |      55.51 |             0.04 |
| sector_top1+s50f     | 1 stock + S50F real  | 236 |     0.94 |  3.71 |   3.5  |   0.63 |       2.35 |      55.51 |             0.07 |


### Net by period (real-futures sample)

| period   |   ('sector_top1', 'n') |   ('sector_top1', 'mean%') |   ('sector_top1', 't_cl') |   ('s50f', 'n') |   ('s50f', 'mean%') |   ('s50f', 't_cl') |   ('sector_top1+s50f', 'n') |   ('sector_top1+s50f', 'mean%') |   ('sector_top1+s50f', 't_cl') |
|:---------|-----------------------:|---------------------------:|--------------------------:|----------------:|--------------------:|-------------------:|----------------------------:|--------------------------------:|-------------------------------:|
| 2015-20  |                     50 |                       1.11 |                      1.95 |              55 |                1.54 |               2.59 |                          55 |                            1.12 |                           2.27 |
| 2021-26  |                    161 |                       0.51 |                      1.63 |             181 |                0.66 |               1.7  |                         181 |                            0.48 |                           1.52 |


### Net ex-property (real-futures sample)

|                  |   n |   mean% |   t_cl |
|:-----------------|----:|--------:|-------:|
| sector_top1      | 148 |    0.7  |   1.97 |
| s50f             | 173 |    1.09 |   3.06 |
| sector_top1+s50f | 173 |    0.73 |   2.34 |


## B. Full sample (real futures where available, proxy before)

| hedge                  | short                  |   n |   gross% |   sd% |   t_cl |   net% |   net t_cl |   net win% |   beta to market |
|:-----------------------|:-----------------------|----:|---------:|------:|-------:|-------:|-----------:|-----------:|-----------------:|
| sector_top1            | 1 stock                | 245 |     1.1  |  3.88 |   3.97 |   0.79 |       2.84 |      56.73 |             0.38 |
| s50f_mixed             | s50f_mixed             | 272 |     1.17 |  4.34 |   3.76 |   0.93 |       2.98 |      57.72 |             0.14 |
| sector_top1+s50f_mixed | sector_top1+s50f_mixed | 272 |     1.01 |  3.79 |   3.91 |   0.7  |       2.73 |      55.51 |             0.09 |


### Net by period (full sample)

| period   |   ('sector_top1', 'n') |   ('sector_top1', 'mean%') |   ('sector_top1', 't_cl') |   ('s50f_mixed', 'n') |   ('s50f_mixed', 'mean%') |   ('s50f_mixed', 't_cl') |   ('sector_top1+s50f_mixed', 'n') |   ('sector_top1+s50f_mixed', 'mean%') |   ('sector_top1+s50f_mixed', 't_cl') |
|:---------|-----------------------:|---------------------------:|--------------------------:|----------------------:|--------------------------:|-------------------------:|----------------------------------:|--------------------------------------:|-------------------------------------:|
| 2015-20  |                     84 |                       1.31 |                      2.51 |                    91 |                      1.45 |                     2.93 |                                91 |                                  1.15 |                                 2.56 |
| 2021-26  |                    161 |                       0.51 |                      1.63 |                   181 |                      0.66 |                     1.7  |                               181 |                                  0.48 |                                 1.52 |


### Cost sensitivity (full sample, net)

|             |   sector_top1 net% |   sector_top1 t_cl |   s50f_mixed net% |   s50f_mixed t_cl |   sector_top1+s50f_mixed net% |   sector_top1+s50f_mixed t_cl |
|:------------|-------------------:|-------------------:|------------------:|------------------:|------------------------------:|------------------------------:|
| (0.2, 0.06) |               0.79 |               2.84 |              0.93 |              2.98 |                          0.7  |                          2.73 |
| (0.2, 0.15) |               0.79 |               2.84 |              0.86 |              2.77 |                          0.66 |                          2.54 |
| (0.3, 0.06) |               0.64 |               2.33 |              0.83 |              2.66 |                          0.58 |                          2.23 |
| (0.3, 0.15) |               0.64 |               2.33 |              0.76 |              2.45 |                          0.53 |                          2.05 |
| (0.4, 0.06) |               0.5  |               1.81 |              0.73 |              2.34 |                          0.45 |                          1.74 |
| (0.4, 0.15) |               0.5  |               1.81 |              0.66 |              2.13 |                          0.4  |                          1.56 |


## Hedge ratios (median)

|                    |   median |
|:-------------------|---------:|
| beta_fut_alone     |     0.69 |
| beta_peer_in_combo |     0.28 |
| beta_fut_in_combo  |     0.46 |

