"""Story animations: short looping explainer cartoons, one per user story.

Each story page shows, top right beside the receipt, a short animation of
what the story means for a person: grandma pays for an organic ginger beer,
the robot cashier prints the receipt, her bank lists the payment in a
statement file, she photographs the receipt, the photo goes into the program
and she answers its questions.  The scenes are small components (``scenes``)
drawn from small actors (``actors``) in the doodle style of selfprivacy.org
(``style``); ``storyboard`` picks the scenes for a story from its steps, and
``render`` turns them into one self-contained animated SVG (CSS keyframes, no
script needed).

Numbers in the drawings come only from the story's real scenario run (the
same plain values as the DAG text); stories without a run show none.
"""
