# Design language

DynamisScience, WorkoutPal and SportsAgentsLab are used by the same staff, often on the same day. They should feel like one family, and each should be recognisable on its own. This page says what is shared, what is ours, and the rules every chart follows. It describes how things look; no product is connected to another.

## Shared by the family

| Rule | Why |
|---|---|
| One blue for everything you can act on and for the thing you are looking at | The eye learns one signal |
| Cool, quiet neutrals; near-black in the dark theme | Colour is left free for the data |
| Hairlines instead of boxes; shadow only on what floats | Structure without weight |
| Geist, one family for words and numbers (SIL Open Font License, stored in the app) | Same voice, no web request |
| Colour never carries a meaning alone: a word or a mark goes with it | Colour-blind readers, printing |
| Motion 120 to 340 ms, `cubic-bezier(.2,.8,.2,1)`, off when the system asks for less | Movement shows what changed |
| Uncertainty and refusals are part of the picture, in plain words | A number without its doubt misleads |

## Ours

**Magenta.** It sits across from the family blue and neither sibling uses it as a lead colour. **Depth.** Our charts are solid objects on a lit stage, because a distribution has a height and a body. The other two products draw flat. The stage is cool grey, not clay.

| Name | Light | Dark | Means |
|---|---|---|---|
| Blue | `#2c50dc` | `#7790f6` | Act here; the first plan; above, higher, gains |
| Magenta | `#d62e86` | `#ea4a9c` | The second plan; below, lower, costs |
| Green | `#17693f` | `#2a8354` | The third plan; a live connection |
| Gold | `#b57d00` | `#c19328` | The fourth plan |
| Grey | `#959cad` | `#737b8c` | No clear difference; background; training load |
| Ink | `#12151c` | `#eef0f5` | Words, reference lines, the middle of a shape |

Blue and magenta mean *up* and *down*, not *good* and *bad*: less load can be the plan. No red or green verdict is given, because the lab does not give verdicts.

The sets were searched, not picked by eye: blue was fixed, the terracotta range was excluded, and all pairs had to stay apart for readers with protan and deutan vision. Worst pair: 11.8 light and 11.6 dark (OKLab distance × 100; 8 is the target), and every colour has at least 3:1 contrast with the background. The weakest case is tritan vision in the light theme, 7.9, so plans are also named at the end of their line.

## Cards and micro plots

The family's own pattern, and one it should keep: WorkoutPal draws a week as small units on day cards, SportsAgentsLab puts a small line on every measure. DynamisScience uses the same card, so a coach can move between the three without learning a new way to read.

A card has one order, everywhere:

| Part | Example | Rule |
|---|---|---|
| What | **P08** Full back, Starter | One subject or one measure |
| How much | **48.7** cm, +12.9% | One large number with its unit; the change beside it, bold only when it is beyond test noise |
| How it went | a line of recent tests | One small shape without a scale |
| What to make of it | Week 1,137, normal | One line of words |

There are four shapes. **Line**: a course in time. **Bars**: amounts, always from zero, and how the values of a column are spread. **Dots**: one mark per person. **Spans**: a mean and its interval for each group.

- The shape shows *how it went*, never *how much*: that is the number's job. So a small shape needs no axis, and two cards must not be compared by height.
- The grey band is what is normal for this one: the scatter of a single test around the person's own usual level. Shading in the colour of the line is uncertainty.
- A shape is quiet, in ink or grey, until something is outside its own normal. Then it takes blue (above) or magenta (below). The eye finds the exceptions without a ranking or a score.
- Players outside their own normal come first in their group. That is a reason to look, not a verdict, and the screen says how many would stand out by chance alone.
- A card that can be pressed lifts a little and opens the full chart, which has the axes, the interval and the table.
- Missing is said in words on the card. It is never drawn as zero.

Where they are: the questions page (five answers from the records), Digital twins, *Everyone* (one card per player), the plans of the scenario lab (the load of every day), the head of every column of a sheet, and *Describe* in the statistics.

## Every chart answers five questions

1. **What is this?** One line above it, always in the same place: "What “7-day taper” changes for each player".
2. **How do I read it?** One short sentence: "One shape per player. The wider it is, the less sure the model."
3. **What do the colours mean?** A legend in words, even for one colour that means "clearly gains".
4. **How much?** A named scale with its unit, fine rules, and the reference ("usual", 0%) drawn stronger than the rest.
5. **What exactly is here?** Point at any mark for its value and its 95% interval. *Numbers* shows the full table.

And:

- The large number and the sentence at the left are the answer; the chart is the reason.
- Where values are read off, the camera looks from far away with a long lens, so equal amounts look equal. Free perspective is only for surfaces and for the opening picture.
- Every place has a picture of its own. Where a table or cards are needed, the picture takes the upper half and they take the lower half.
- A scale fits the data and includes its reference. It never has two units.
- Text is ink, never the colour of its series. The mark beside it carries the colour.
- Results of models are sentences: "With each extra unit of week, grip is 0.87 N higher". When the interval includes zero the sentence starts with "No clear link".

## Where it lives

`studio/style.css` names every colour once. `studio/kit.js` turns them into light for the stage and draws scales, legends, pointer readings, cards and micro plots for every place. `studio/research.js` holds the statistics and experiments, on the same stage and rail. `docs/lab/concept` keeps the earlier terracotta mock-up as a record.
