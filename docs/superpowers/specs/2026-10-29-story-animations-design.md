# Story animations — design

Date: 2026-10-29. Branch: `story-animations` (on top of `visualisation-fix`).

## Goal

A reader who never kept accounts should see, on every story page, what the
story means in daily life. Each page shows a short looping animation, top
right beside the receipt: grandma pays for an organic ginger beer, the robot
cashier prints the receipt, her bank lists the payment in a statement file
she downloads, she photographs the receipt, the photo goes into the program,
and she answers its questions. Later steps follow when the story reaches
them: finding the bank payment, the money book, the overview.

## Style

After selfprivacy.org's illustrations: dark indigo ink (`#2b1d4c`) with round
caps and small gaps in the strokes, flat pastel Nord-like fills, soft blob
backgrounds with contour squiggles, simple faces with dot eyes and rosy
cheeks. The drawings are static in selfprivacy.org; the motion is ours.

## Architecture (`user_stories/dag/animation/`)

| Module       | Role                                                                                                                              |
| ------------ | --------------------------------------------------------------------------------------------------------------------------------- |
| `style`      | palette, gapped ink strokes, blobs                                                                                                |
| `actors`     | grandma, robot cashier, bank, cash machine, phone, laptop, props                                                                  |
| `scenes`     | one builder per step on a 480 x 232 stage; `Ctx` holds the story data                                                             |
| `storyboard` | story -> scenes (DAG path layers in pipeline order, section fallback, "this story" from `segment_nodes`, at most 9 scenes / 30 s) |
| `render`     | scenes -> one SVG with CSS keyframes on a single shared timeline                                                                  |
| `page`       | the header figure, its CSS, and the page script                                                                                   |

One shared timeline means the SVG animates on its own (also as `<img>`), and a
page can still jump it to a moment by setting every animation's
`currentTime`. `data-scenes` lists each scene's start, end and DAG layers.

## Data honesty

Drawings show numbers only from the story's golden run (the plain values of
`scenarios/harness/display.py`) or the story's own DAG node labels; scenario
stories show their real receipt image. Stories without a run show no
numbers. The ginger beer is an illustration, never a price.

## Behaviour on the page

- A Pause/Play button; a link to the standalone SVG.
- While the demo video plays, the cartoon shows the scene of the DAG step the
  video is on (node -> layer -> scene) and loops it until the step changes.
- `prefers-reduced-motion: reduce`: a still frame of the story's own scene.

## Tests (`test/site/test_story_animations.py`)

Every story gets an animation of 1-9 scenes within 30 s, in pipeline order;
all its text passes the plain-words guard; every drawn amount or date comes
from the story's run or node labels; the scenario stories show their real
amounts; each story page has the figure first in its header.
