# Endurance capacity protocol 1

Written before any confirmation seed is evaluated. Development seeds start at 3100000 and confirmation seeds at 3200000. The method itself is unchanged by this study.

* **Aim.** Check that `capacity` recovers a known critical power, a known W′ and the best power for 10 minutes.
* **Mechanisms.** Power falls towards critical power (mean 250 W, SD 30) by W′ (mean 18 kJ, SD 3) over the duration, with 3% scatter per effort.
  * `squad`: 8 persons, 4 efforts of 150 to 780 s.
  * `one_person`: 1 person, 5 efforts.
  * `three_efforts`: 8 persons, 3 efforts each.
  * `not_maximal`: as `squad`, but one effort of every person is 10% below the maximum. The method cannot know this. The study reports how far coverage falls and how often the page warns. It is not judged.
* **Estimands.** Critical power, W′ and 10-minute power of the first person. A person who is left out counts as a miss.
* **Performance.** Coverage of the 95% ranges with its Monte Carlo SE, over 2000 replicates per mechanism.
* **Acceptance.** Coverage from 0.93 to 0.97 in the first three. Refusals at most 1%. A miss is kept, reported and written into the restrictions.

These are synthetic mechanisms. They do not show that the two-parameter relation holds for real athletes.
