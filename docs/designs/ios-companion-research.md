# Research: what a kitchen app on a phone is for

Read on 2027-01-01 for `docs/spec/21-phase-6-kitchen-companion.md`. Vote counts are as
of that day.

## The question

The iPhone app starts as a receipt camera (`docs/spec/19-phase-6-ios-capture.md`). What
else is worth building for a phone that reaches the household's server only now and
then? The owner brought three stories: Cook, Shop and Capture.

## What people ask for

| Finding | Where | What it changed |
|---|---|---|
| Knowing what is at home, and which recipes that allows, is asked for again and again | [Mealie #2448](https://github.com/mealie-recipes/mealie/discussions/2448), 38 votes; [KitchenOwl #10](https://github.com/TomBursch/kitchenowl/issues/10), 11; [KitchenOwl #1040](https://github.com/TomBursch/kitchenowl/issues/1040), 7 | Cook is a slice of its own (6G) |
| Mealie's maintainers decline it because of "the constant manual upkeep" | [Mealie #2448](https://github.com/mealie-recipes/mealie/discussions/2448) | The server guesses from receipts; nobody keeps a list (5A) |
| People want what they bought to count as on hand without entering it again | [Mealie #2448](https://github.com/mealie-recipes/mealie/discussions/2448), [#8951](https://github.com/mealie-recipes/mealie/discussions/8951) | Purchases drive the guess |
| Clearing an ingredient after cooking is wrong when a pack holds more than was used | [Mealie #8951](https://github.com/mealie-recipes/mealie/discussions/8951) | "Cooked it" alone never marks anything as gone |
| Precision is not needed: "no need to be very precise" about what is left | [Mealie #2448](https://github.com/mealie-recipes/mealie/discussions/2448) | No quantities |
| Timers in steps are wanted | [Mealie #1573](https://github.com/mealie-recipes/mealie/discussions/1573), 37 votes | At the stove (6F) |
| Mealie removed its timer, because a web page rings only while it is open | [Mealie #4857](https://github.com/mealie-recipes/mealie/pull/4857) | Timers are a reason for a native app |
| A step-by-step view is wanted | [KitchenOwl #206](https://github.com/TomBursch/kitchenowl/issues/206), 15 votes | One step at a time (6F) |
| Couples want one list and one plan, and some share a login to get it | [Hacker News, 32319352](https://news.ycombinator.com/item?id=32319352), [32322416](https://news.ycombinator.com/item?id=32322416) | Decide together (6J) |
| Someone can dislike a fixed meal plan and still struggle to decide each week | [Hacker News, 45765045](https://news.ycombinator.com/item?id=45765045) | 6J is a shortlist, not a calendar |

No app turned up that clearly answers "this looks good; what could I make, and what
else would I need?" for someone in a shop. That was one search of app listings, so it
suggests a gap and does not prove one.

## Does using up food at home work?

[Cooper et al. 2023](https://doi.org/10.1016/j.resconrec.2023.106986)
([open copy](https://edepot.wur.nl/629394)) ran two five-week randomised studies, with
1,205 households in Canada and 1,047 in the United States. Households were asked to
make one meal a week from food that might otherwise be thrown away, using flexible
recipes.

| | Against their own baseline | Against the control group |
|---|---|---|
| Canada | 33% less waste | 27% less |
| United States | 46% less | 33% less |

- Baskets, clips and whiteboards to make the food more visible made no difference.
- Three weeks worked as well as five.
- Eight weeks later waste was rising again, and the difference from the control group
  was no longer significant. A monthly reminder did not change that. The authors
  suggest trying weekly prompts.

**Read it with care.** Unilever, which sells Hellmann's, paid for the study in full and
paid the authors an honorarium. People reported their own waste. The control group's
reported waste also fell, by 14% in Canada.

What it supports is modest: one planned meal a week is a better bet than a stream of
expiry warnings. It does not show that an app would have the same effect.

## What the phone can do

From Apple's [AlarmKit documentation](https://developer.apple.com/documentation/alarmkit),
its [scheduling article](https://developer.apple.com/documentation/alarmkit/scheduling-an-alarm-with-alarmkit)
and [WWDC25 session 230](https://developer.apple.com/videos/play/wwdc2025/230/):

- It needs iOS 26 or later, and the person's permission.
- An alert sounds through silent mode and Focus.
- A countdown appears on the Lock Screen and in the Dynamic Island. It needs a Live
  Activity in a widget extension.
- A cooking timer is Apple's own example.
- These pages do not say how many timers can run at once.

## What was measured here

Counted on the tracked recipes in `cooklang-recipes`:

| | |
|---|---|
| Recipes | 301, in 380 KB of text |
| Ingredients in the median recipe | 10, or 6 without the 17 most common names |
| Recipes with a timer | 265, with 898 timers, none named |
| Recipes that give a time | 175 |
| Recipes that use shrimp | 6 |

Names were counted as written, before they are matched to ingredients, so matched
figures will differ a little.

## Limits

- Votes come from people who host their own software. They are not typical households.
- Most articles on pantry apps are written by companies that sell one. None is used here.
- Reddit, where much of this is discussed, could not be searched.
- The household's own habits matter more than any of this, which is why each slice
  starts with a check.
