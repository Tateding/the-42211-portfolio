from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib.ticker as mt
import pandas as pd
import numpy as np

root = Path(__file__).parent
data = pd.read_csv(root / 'history.csv', index_col=0, parse_dates=True)
inflation = data.pop('inflation')
wealth = (1 + data).cumprod()
real = wealth.div((1 + inflation).cumprod(), axis=0)
drawdown = wealth / wealth.cummax().clip(lower=1) - 1
ten = real.pct_change(120).add(1).pow(0.1) - 1
ten.iloc[119] = real.iloc[119] ** 0.1 - 1
annual = real.iloc[-1] ** (12 / len(data)) - 1
labels = {'Target_42211': '42211', 'US_market': 'US stocks',
          'US_market_60_40': '60/40', 'Golden_Butterfly': 'Golden Butterfly',
          'Permanent_Browne': 'Permanent', 'All_Weather': 'All Weather'}
colors = ['#007866', '#36496A', '#CB7025', '#835691', '#617E92', '#9B5943']
plt.rcParams.update({'font.size': 12, 'text.color': '#172F42',
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.spines.left': False, 'axes.spines.bottom': False,
                     'xtick.color': '#486075', 'ytick.color': '#486075',
                     'svg.fonttype': 'none', 'font.family': 'DejaVu Sans'})

def panel(title, subtitle, size=(11, 5.6)):
    fig, ax = plt.subplots(figsize=size, facecolor='#F7F9F8')
    fig.subplots_adjust(left=.10, right=.96, top=.77, bottom=.16)
    fig.text(.055, .89, title, fontsize=21, weight='bold')
    fig.text(.055, .815, subtitle, fontsize=12)
    ax.set_facecolor('#F7F9F8')
    ax.grid(axis='y', color='#DAE2E5')
    ax.set_axisbelow(True)
    ax.tick_params(length=0, pad=7)
    return fig, ax

fig, ax = panel('How much growth came with each drawdown?',
                'March 1977 to May 2026   /   Monthly proxies   /   Higher returns and shallower losses are preferable')
for (key, label), color in zip(labels.items(), colors):
    loss = -drawdown[key].min()
    ax.scatter(loss, annual[key], s=155 if key == 'Target_42211' else 75, color=color)
    left = loss > .45
    ax.annotate(label, (loss, annual[key]), xytext=(-11 if left else 11, 0),
                textcoords='offset points', ha='right' if left else 'left',
                va='center', weight='bold', color=color)
ax.set(xlim=(.14,.53), ylim=(.038,.09), xlabel='Maximum nominal loss from peak', ylabel='Real CAGR')
ax.xaxis.set_major_formatter(mt.PercentFormatter(1,0))
ax.yaxis.set_major_formatter(mt.PercentFormatter(1,0))
fig.savefig(root / 'tradeoffs.svg')

def lines(frame, title, subtitle, name):
    fig, ax = panel(title, subtitle, (11, 6))
    for i, column in enumerate(frame):
        ax.plot(frame.index, frame[column], color=colors[i], lw=2.6 if i == 0 else 1.5,
                label=column, zorder=5-i)
    ax.axhline(0, color='#83929D', lw=.8)
    ax.yaxis.set_major_formatter(mt.PercentFormatter(1,0))
    ax.legend(loc='upper center', bbox_to_anchor=(.5,-.10), ncol=4, frameon=False)
    fig.savefig(root / name)

lines(ten[list(labels)[:3]].dropna().rename(columns=labels),
      'The return on each ten-year holding period',
      'Annualized after inflation   /   Each point marks the end of a decade   /   Historical proxies',
      'decades.svg')
tracker = pd.read_csv(root / 'tracker.csv', index_col=0, parse_dates=True)
lines(tracker - 1, 'Since the first public repository date',
      '27 July to 16 December 2026   /   Cumulative USD total return   /   Model portfolio',
      'tracker.svg')
print(pd.concat([annual, drawdown.min(), ten.min()], axis=1).round(5))

