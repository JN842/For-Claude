# Enter before the announcement vs after it (S50F hedge, months 2,3,4,8,9,10)

K = 10 slots of capital. Announcement day = 14-day rule (latest possible), so the confirm step is late, i.e. conservative.

## Designs

| design                                      |   trades |   hold (days) |   net mean % |   median % |   sd % |   t_cl |   win % |   worst % |   DD (trade units) % |   K=10: per year % |   K=10: max DD % |   2015-20 % |   2021-26 % |
|:--------------------------------------------|---------:|--------------:|-------------:|-----------:|-------:|-------:|--------:|----------:|---------------------:|-------------------:|-----------------:|------------:|------------:|
| after announcement (A_rule → X−1)           |      210 |          6.08 |         1.54 |       0.85 |   4.45 |   5.36 |   63.81 |    -15.44 |               -26.28 |               2.76 |            -2.63 |        1.86 |        1.38 |
| after announcement + SL 5%                  |      210 |          5.96 |         1.48 |       0.85 |   4.49 |   4.79 |   63.81 |    -10.45 |               -25.3  |               2.66 |            -2.53 |        1.76 |        1.35 |
| before announcement, X^−15, confirm         |      184 |         13.29 |         0.9  |       0.71 |   6.37 |   1.64 |   58.7  |    -26.77 |              -110.17 |               1.44 |           -11.02 |        1.57 |        0.49 |
| before announcement, X^−15, confirm + SL 5% |      184 |         11.66 |         0.64 |       0.62 |   6.06 |   1.23 |   55.98 |    -13.97 |               -73.78 |               1.02 |            -7.38 |        0.96 |        0.44 |
| before announcement, X^−20, confirm         |      187 |         18.27 |         1.17 |       0.91 |   7.25 |   1.88 |   57.75 |    -27.09 |              -111.57 |               1.86 |           -11.16 |        2.01 |        0.68 |
| before announcement, X^−20, confirm + SL 5% |      187 |         15.77 |         0.78 |       0.55 |   6.88 |   1.36 |   53.48 |    -14.35 |               -63.15 |               1.25 |            -6.32 |        1.59 |        0.3  |


## What happens to the X^−20 entries

| status                 |   trades |   share |   net_mean |   net_total |   hold |
|:-----------------------|---------:|--------:|-----------:|------------:|-------:|
| announced, yield < 3%  |       48 |   25.67 |       0.29 |       13.8  |  13.67 |
| confirmed              |      120 |   64.17 |       1.88 |      225.91 |  19.52 |
| not public by deadline |       19 |   10.16 |      -1.12 |      -21.22 |  22    |


## Confirmed trades: where the return is earned

|                              |   value |
|:-----------------------------|--------:|
| confirmed trades             |  120    |
| mean return entry → A_rule % |    0.26 |
| mean return A_rule → X−1 %   |    1.87 |
| t_cl entry → A_rule          |    0.4  |
| t_cl A_rule → X−1            |    4.8  |

