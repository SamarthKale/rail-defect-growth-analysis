# Rail defect growth analysis

This software compares saved ultrasonic (USFD) recordings of the same railway track and shows two things:

1. **Every defect the tester recorded.** Nothing is filtered, scored or hidden.
2. **A short list of weaker echoes that seem to be growing**, for the team to re-check by hand.

It runs offline on an ordinary office computer. Nothing is sent anywhere.

> **Status: working prototype, tested on simulated track only.** It has not been tested on real railway recordings and must not be used for safety decisions. The normal USFD rules always apply first.

![Spots to check](docs/spots-to-check.png)

## Start it

**Windows:** double-click `run.bat`. It needs [Python 3.9 or newer](https://www.python.org/downloads/). The first start installs NumPy, which needs the internet once.

**Any computer:**

```
pip install -r requirements.txt
python -m defect_growth
```

Your browser opens with a simulated 100 km section, so you can try everything straight away.

## The screens

| Screen | What it shows |
|---|---|
| Recorded defects | Every echo at or above the defect level, on every run, exactly as recorded |
| Spots to check | Weaker echoes ranked by how they are changing, with the reason and a place to record the hand check |
| Line-up | How closely the runs match, measured on welds |
| Accuracy test | Results on simulated track where the true flaws are known |
| Recordings | Load your own files, or go back to the simulated section |

![Recorded defects](docs/recorded-defects.png)

## How it works

1. **Line up.** Position drifts between runs. Welds seen on both runs act as fixed points, and positions between them are adjusted.
2. **Correct.** If every weld reads higher on one run, the machine setting changed, not the rail. That difference is removed.
3. **Follow.** Each echo is looked for at the same place, depth and probe on earlier runs. A missing echo means "too weak to record", not zero.
4. **Score.** Bayesian statistics weigh three explanations: a stray echo, a steady harmless mark, or a growing crack. Growth is measured against traffic carried (GMT).

## Results on simulated track

A list of 50 spots per 200 km, over 40 simulated sections for each condition. "Worsening" means a flaw that will reach the defect level before the next run.

| Kind of list | Worsening flaws caught |
|---|---|
| Latest echo only | 13% |
| Change since last run | 4% |
| **Comparing all runs** | **44%** |

- It was ahead in all 12 conditions tried. In the hardest, fast-growing cracks, it caught 23%.
- About 1 in 10 spots on the list was a worsening flaw.
- Most worsening flaws were still missed. The list only adds checks and never replaces one.
- 95% of welds lined up within 0.2 m.

![Accuracy test](docs/accuracy-test.png)

Run it again with `python -m defect_growth.benchmark 40`.

## What it cannot do yet

- **Read the testers' original files.** It reads its own simple CSV format, shown on the Recordings screen. Readers for real testers need sample files from Railways.
- **Find welds in a raw B-scan.** The CSV must already mark them.
- **Give a true probability.** The priority is an order, not a chance, until it is calibrated on real recordings.
- **Use the USFD Manual's own defect classes.** The 60% defect level is a setting you can change, not the official IMR or OBS rule.
- **See what the probes did not record.** Some cracks give no echo at all.

## Check the code

```
python -m unittest discover -s tests
```

The 25 checks include one that builds 60 simulated sections and confirms no recorded defect is ever missing from the Recorded defects screen.

`python -m defect_growth --write-samples samples` saves example recordings to load by hand.

## Credits

By [Samarth Kale](https://github.com/SamarthKale), for the Indian Railways RailTech challenge IC0000000177, with code written using an AI assistant (Claude). The Anek typeface is by Ek Type, under the SIL Open Font License.
