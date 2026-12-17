import sys, json, re, datetime as dt
import xlrd, pandas as pd
S = sys.argv[1]; OUT = sys.argv[2]
START = pd.Timestamp('2021-12-17')
GAL = 42.0          # gallons per barrel
BBL_T = 7.33        # barrels per tonne of crude (approx.)

def eia(code, name):
    s = xlrd.open_workbook(f'{S}/eia/{code}.xls').sheet_by_name('Data 1')
    rows = [(xlrd.xldate_as_datetime(s.cell_value(r,0), 0), s.cell_value(r,1)) for r in range(3, s.nrows)]
    return pd.Series({d: v for d, v in rows if v != ''}, name=name, dtype=float)

brent = eia('RBRTEd', 'brent_usd_bbl')
p = {
 'usgc_gasoline': eia('EER_EPMRU_PF4_RGC_DPGd', 'g') * GAL,
 'nyh_gasoline':  eia('EER_EPMRU_PF4_Y35NY_DPGd', 'g') * GAL,
 'usgc_ulsd':     eia('EER_EPD2DXL0_PF4_RGC_DPGd', 'g') * GAL,
 'nyh_ulsd':      eia('EER_EPD2DXL0_PF4_Y35NY_DPGd', 'g') * GAL,
 'usgc_jet':      eia('EER_EPJK_PF4_RGC_DPGd', 'g') * GAL,
}
r = pd.DataFrame({'brent_usd_bbl': brent, **{k + '_usd_bbl': v for k, v in p.items()}})
for k in p:
    r[k + '_crack_vs_brent'] = r[k + '_usd_bbl'] - r['brent_usd_bbl']
r['usgc_321_crack_vs_brent'] = (2*r['usgc_gasoline_usd_bbl'] + r['usgc_ulsd_usd_bbl'])/3 - r['brent_usd_bbl']
r = r[r.index >= START].dropna(subset=['brent_usd_bbl']).round(2)
r.index.name = 'date'
r.to_csv(f'{OUT}/refining_cracks_daily_proxy.csv')

def sina(sym):
    t = open(f'{S}/cn/{sym}.txt', encoding='utf8').read()
    j = json.loads(t[t.index('(')+1 : t.rindex(')')])
    return pd.Series({pd.Timestamp(x['d']): float(x['c']) for x in j}, dtype=float)

y = json.load(open(f'{S}/cn/CNY.json'))['chart']['result'][0]
fx = pd.Series(y['indicators']['quote'][0]['close'],
               index=pd.to_datetime(y['timestamp'], unit='s').normalize(), dtype=float)
fx = fx[~fx.index.duplicated(keep='last')].dropna()

c = pd.DataFrame({'dce_pp_cny_t': sina('PP0'), 'dce_lldpe_cny_t': sina('L0'),
                  'czce_px_cny_t': sina('PX0'), 'ine_sc_crude_cny_bbl': sina('SC0')})
c = c[c.index >= START]
c['usdcny'] = fx.reindex(c.index, method='ffill')
c['ine_sc_crude_cny_t'] = c['ine_sc_crude_cny_bbl'] * BBL_T
for k in ['pp', 'lldpe', 'px']:
    col = {'pp':'dce_pp_cny_t','lldpe':'dce_lldpe_cny_t','px':'czce_px_cny_t'}[k]
    c[f'{k}_minus_crude_cny_t'] = c[col] - c['ine_sc_crude_cny_t']
    c[f'{k}_minus_crude_usd_t'] = c[f'{k}_minus_crude_cny_t'] / c['usdcny']
c = c.round({'usdcny':4}).round(2)
c.index.name = 'date'
c.to_csv(f'{OUT}/petchem_spreads_daily_proxy_china.csv')
print(r.shape, r.index.min().date(), r.index.max().date())
print(c.shape, c.index.min().date(), c.index.max().date(), 'PX from', c['czce_px_cny_t'].first_valid_index().date())
print(r.tail(3).T); print(c.tail(3).T)
print(r.describe().loc[['mean','min','max']].T.round(1))
print(c[[x for x in c if 'minus' in x and 'usd' in x]].describe().loc[['mean','min','max']].T.round(0))
