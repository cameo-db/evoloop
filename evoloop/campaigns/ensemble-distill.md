# Distil an ensemble into fast students

## Purpose

An ensemble of good models is usually more accurate than any one of them, and as many times slower as it has
members. This protocol builds the ensemble from models the person already has (usually the full retrains of a
[downsample-model-search](downsample-model-search.md)), stores its combined outputs once, and distils it into
single students: one student under a limit, or students across a range of speeds. The students are searched with
evoloop, the best are retrained in full, and they can be fine-tuned afterwards.

The two search skills it uses are `model-distillation` (one student at a target speed or size) and
`distillation-frontier` (one search per speed band, giving a curve of accuracy against speed). Read both
(`evoloop skills NAME`) before starting; this protocol covers what happens around them.

## When to use it, and when not

| Use it when | Skip it, or a stage of it, when |
|---|---|
| the person needs predictions faster or cheaper than the ensemble gives, or one model to ship | speed and cost of prediction do not matter: use the ensemble itself and stop after stage 1 |
| several good models exist, or can be trained | one model is enough and no ensemble is better than it by more than the noise: distil nothing, or shrink that model (`model-efficiency`) |
| the ensemble is better than its best member by more than the noise | the ensemble's gain is within the noise: a student of it can only match a single model, so distil the best single model (`model-distillation`) or skip |
| the licences of the data and of every member allow training a new model on their outputs | a licence forbids distillation or redistribution (full-pipeline, P4) |
| inputs can be perturbed or generated meaningfully | (only stage 4 needs this; without it, students learn from measured inputs only) |

## Stages

```mermaid
flowchart TD
  M[models retrained in full] --> B[1. combine the members: rule, size, labels]
  B --> C[2. store the combined output and its spread]
  C --> D{3. one student under a limit, or a curve?}
  D -- one --> E1[model-distillation search]
  D -- curve --> E2[distillation-frontier: one search per band]
  C --> F[4. augmentation labelled by the ensemble]
  F -.-> E1
  F -.-> E2
  E1 --> G[5. finalists, gated on the target hardware]
  E2 --> G
  G --> H[6. retrain finalists in full]
  F -.-> H
  H --> I[7. optional: fine-tune with replay]
  H --> J[final evaluation]
  I --> J
```

Stages 4 and 7 are optional. The searches of stage 3 are usually run on a cheaper proxy, by the
[downsample-model-search](downsample-model-search.md) protocol (instance `students`), reusing the teachers' subset.

## What to measure before asking

All costs are compute-hours on the hardware the stage uses; say which.

- **t_member**: prediction time per example of each candidate member, at the precision it will be used in. The
  ensemble's cost per example is their sum.
- **The output**: its type (a number per output, a probability over classes, a hard label), and how many outputs
  per example.
- **The member curves**: the validation score of the combined ensemble at sizes 1, 2, 3, ... under each selection
  rule the person may want (E3). This costs only prediction.
- **C_student**: compute-hours to train one typical student without augmentation, and with each augmentation
  option you will offer (time part of a run of each).
- **The speed reference**: a fixed network (the published model's architecture, or the best single member) timed
  on the target hardware in its own fastest suitable precision.

## Questions

### Stage 1: the ensemble

#### E1. How are members combined, and what is stored for the students?

| Option | Fits | Stored per example |
|---|---|---|
| mean and variance per output | regression | two numbers per output |
| mean of predicted probabilities, or of logits with a temperature | classification with probabilities | one vector of class scores (and its spread across members, if wanted) |
| top few classes or a compressed form | very large outputs (many classes, long profiles) where full storage is too large | the kept values and their positions |
| majority vote | members that give only hard labels | one label, and the vote share as its confidence |

- **Recommend** from the output type. For classification, recommend storing logits or log-probabilities rather than
  rounded probabilities, so a temperature can still be chosen later.
- **Cost:** storage of about examples x outputs x bytes per value x 2 (value and spread); state it in bytes for
  their data, and offer the compressed form if it does not fit.
- **Record:** the rule, what is stored, and its size.

#### E2. Are the training rows labelled in-sample or out-of-fold?

Members were trained on the training rows, so their predictions there are better than they would be on new data:
a student learns the members' fit, including some of their overfitting.

| Option | Means | Cost |
|---|---|---|
| in-sample | each member predicts on the rows it was trained on | prediction only |
| out-of-fold | the training rows are split into K folds; each member is retrained K times, each time without one fold, and labels the fold it did not see | about K x members x the full training cost of a member |

- **Recommend** in-sample when members do not overfit much (training and validation scores close), or when the
  out-of-fold cost is out of the budget; out-of-fold when members fit the training set much better than
  validation and the budget allows. Inputs of an augmentation pool (stage 4) are already out-of-sample.
- **Record:** the choice, and K if out-of-fold.

#### E3. Which members, how many, and how are they weighted?

Show a curve of validation score against the number of members for each selection rule, and choose the rule and
the size together.

| Rule | Means |
|---|---|
| top n by validation score | simple; may hold near-copies of one design |
| the best of each design family or behaviour group, then by score | more different errors per member, so more gain per member |
| greedy forward selection | adds the member that most improves the combined score |
| weighted blend | members' weights fitted on held-out data |
| stacking | a small model that combines the members, fitted on held-out data |

- **Recommend** the smallest size whose score is within the noise of the best point on its curve, under the rule
  whose curve reaches it with fewest members. More members add labelling cost (every stored and augmented label is
  computed by every member) and nothing the students can learn.
- **Selection on validation is optimistic.** Every rule that chooses by validation score, top n included, makes the
  validation score of the result look better than it is; greedy selection, weights and stacking more so. Fit
  weights and stacking on a held-out set that is not the validation set (a slice of training data the members did
  not see, or out-of-fold predictions from E2), or say that the reported score is biased.
- **Worked example:** in a genomic regression campaign, averaging the top models of an ordinary score search, mostly
  of one family, was clearly better than the best member; a search for deliberately different members
  (`model-ensemble-members`) was not needed there.
- **Record:** the rule, the size, the member list, the curves you showed, and where weights were fitted.

#### E4. A member failed: what now? (only when it happens)

A retrain that crashed, or a member whose outputs are not finite on some inputs (often an overflow at reduced
precision).

| Option | Means |
|---|---|
| rerun it (at higher precision if it overflowed) | keeps the chosen ensemble; one more training or prediction pass |
| replace it with the next model on its curve | keeps the size |
| drop it | a smaller ensemble |

- **Recommend** rerunning at higher precision for an overflow, replacement for a crash if the next model is within
  the noise of it. Never combine non-finite outputs.
- **Record:** what failed, and what was done.

### Stage 2: store the combined output and, where defined, its spread across members

Not a question: run every member over every training and validation input, combine as chosen in E1, and store the
result (with its spread across members where E1 defines one). Students train against the stored values instead
of running the ensemble. Store each member's test predictions as well, for the final evaluation; nobody reads
their scores until then.

If the input has transformations that do not change the true output and the members were trained to respect them
(flipping a natural image left to right, permuting the elements of a set, reading a DNA sequence from the other
strand), each member predicts on the input and its transformed copies, and the predictions are averaged. Say that
you will do this, and why (it lowers the labels' noise for one extra prediction pass per transformation); do it
unless the person objects.

### Stage 3: the student search

#### E5. One student under a limit, or a curve across speeds?

Usually answered by the campaign's goal (full-pipeline, P1) and deployment target (P10). Ask only if it was not.

| Option | Means |
|---|---|
| one student under the hard limit | one `model-distillation` search, with the limit as `limits` |
| students across speed bands | one `distillation-frontier` search per band |

- **Recommend** one student when the person has named a limit; a curve only when they have not and will choose
  later.
- **Record:** the choice and the limit or the bands (E6).

#### E6. The speed bands (only for a curve)

Three parts, one at a time: how many bands, where their edges are, and how many students each band's search may
train.

- **Edges:** recommend placing them at speeds the person can name: a member's speed (the slowest useful student), a
  published model's speed, a throughput or latency they need on the target hardware, and steps between them, often
  geometric (each band a constant factor faster). Speeds are ratios to the speed reference.
- **Number of bands and students per band:** each band is a search, and below about 40 designs a search's population
  does not have time to form (`docs/which-search.md`). If the budget gives a band fewer than that, offer two
  remedies: fewer bands, or `strategy.mechanism: greedy` in each band's search so every edit builds on its band's
  best. Recommend an equal share of students as the starting point, and more for the band the person cares most
  about.
- **Cost:** the sum over bands of students x C_student(band).
- **Record:** edges, number, students per band, the mechanism, the speed reference, its precision and hardware.

#### E7. On what data does the student search run?

| Option | Means |
|---|---|
| the same subset the teachers were searched on | scores comparable with a reference row for the best single member at that data size |
| all the data | no proxy; finalists may still be retrained, for instance with augmentation (E8) or a longer schedule |
| another proxy | chosen by [downsample-model-search](downsample-model-search.md), D1 to D4, instance `students` |

- **Recommend** by the cost rule of downsample-model-search D2, with the student's cost in place of a design's;
  when a fraction is used and the teachers were searched on one, reuse the same subset.
- **Record:** as in downsample-model-search.

**Targets.** By default the student search's recipe blocks for the loss and the targets are open: the
`model-distillation` skill has the writers search the mix of measured and ensemble targets and the use of the
spread. One idea they can try is a loss matched to the score: when the score is computed per output or per class
(a correlation per output, an accuracy per class), a loss term that computes the same thing. Tell the person this
is open, and fix any part of it they want fixed (for example "measured targets always carry some weight").

### Stage 4: augmentation labelled by the ensemble

Augmentations fall into three kinds by what they do to the ensemble's output:

| Kind | Example | Label |
|---|---|---|
| the ensemble's output does not change | a transformation the members are invariant to, or averaged over in stage 2 | the stored label applies as it is |
| the true label does not change but the ensemble's output does | a random crop or a small shift: the class is kept, the members' probabilities move | label it with the ensemble; the stored label is a worse target |
| the true label changes | random mutations, insertions and deletions, mixing two inputs, synthetic inputs | must be labelled by the ensemble |

Inputs of the last two kinds give students far more training signal than the measured set, and each costs
ensemble prediction. What suits each input type:

| Input | Augmentations |
|---|---|
| images | geometric (crops, flips, rotations) and colour changes; mixup and cutmix (blends of two images) |
| text | masking or replacing tokens; back-translation (translating out and back) |
| tabular rows | noise on numeric features; interpolation between rows; MUNGE (resampling features from near neighbours) |
| biological sequences | random mutations, insertions and deletions, inversions, shuffles; EvoAug is one such set |

The three parts below are one decision, asked one at a time in this order, because each depends on the one before.

#### E8a. What share of each batch is augmented?

- **Recommend** measuring it: train one student at two or three shares with everything else fixed, and take the
  best. If there is no budget for that, say that the share is a guess, and leave it as a recipe choice the search
  may change.
- **Cost:** two or three student trainings.
- **Record:** the share and how it was chosen.

#### E8b. How are augmented inputs labelled, in the search and for the finalists?

| Option | Means | Cost |
|---|---|---|
| none | students learn from measured inputs, the stored labels and augmentations of the first kind | nothing extra |
| a stored pool labelled once | P augmented inputs generated once and labelled by the whole ensemble; every student samples from it | members x P x t_member, once; storage for P inputs and labels |
| live labelling by m random members | each batch's augmented inputs are labelled during training by m members chosen at random | students x epochs x augmented inputs per epoch x m x t_member, paid by every student |

Ask it for the student search and for the finalists' retraining; the answers need not be the same.

- **Recommend with the cost rule.** Compute both costs for the students in question: the pool's M x P x t_member
  once, and live labelling's S x E x A x m x t_member, where S is students, E epochs per student, A augmented inputs
  per epoch (the share from E8a times the examples seen). Live labelling also slows every student's epoch, which
  counts against job time limits. Live gives a fresh input every time and a noisier label (m members, not all); a
  pool repeats inputs once students have seen it all, and its labels come from the whole ensemble. For a search
  over many students, the live cost multiplies by S and usually dominates: recommend none or a pool in the search,
  and a pool or live labelling for the few finalists. Recommend live only when S x E x A x m is smaller than
  M x P, or when a pool large enough would not fit in storage.
- **Learners that do not train in batches** (gradient-boosted trees, random forests, closed-form fits): live
  labelling does not apply. The pool is an enlarged fixed training set: measured rows plus augmented rows labelled
  by the ensemble, sized by a learning curve (the student's validation score at two or three pool sizes).
- **Worked example:** in a genomic regression campaign, live labelling inside a student search made each student
  several times more expensive and its gains stopped early; a pool labelled once by the whole ensemble cost about as
  much as a handful of students, and retraining the finalists with it gave a small, consistent gain.
- **Record:** the strategy for the search and for the finalists, with both cost estimates.

#### E8c. How large a pool, which augmentations, and does the ensemble still know what it is labelling?

Only for a pool.

- **Size:** state it as copies of the training set. Recommend the size that covers the students' training without
  repeating an augmented input too often (epochs x the augmented share, in copies), capped by the labelling cost and
  the storage the person can give; for non-batch learners, the learning curve of E8b.
- **Augmentations:** list those that suit the input type, each with its strength, and ask which to include.
  Recommend a mixture of kinds over one kind at high strength.
- **Out-of-distribution check:** the further an augmented input is from the data the members were trained on, the
  less their labels can be trusted. On a sample of augmented inputs at each strength, compare the members'
  disagreement (the spread) with their disagreement on validation inputs. If it is much larger, the members are
  guessing there: reduce the strength, or weight those labels by their spread.
- **Record:** copies, kinds and strengths, the generating seed, the out-of-distribution check's result, the pool's
  path and checksum.

### Stage 5: finalists

#### E9. Which students go on to retraining in full?

Ask after each band's search has ended, never from a snapshot of a running search.

| Part of the rule | Question |
|---|---|
| how many per band (or in total, for one student) | recommend from the retraining budget and from gaps in the scores, as in downsample-model-search D5 |
| a floor on a second metric | does a metric the person cares about (one the ensemble or the published model does well) have a floor a finalist must meet? recommend one if the leaderboard shows students that are better on the score and worse on it |
| spread over speed | the best few by score, or the best at the slow, middle and fast part of each band? recommend spread when the person will choose a speed later |

**Gate, not a question:** every finalist is timed on the target hardware (full-pipeline, P10) against the hard
limit before it is retrained. Speeds measured during the search, on the search's hardware, are provisional; a
finalist that fails the limit there is dropped and the next one taken.

- **Record:** the rule, the floor and its source, the gate's timings, and the finalist list.

### Stage 6: retrain finalists in full

Each finalist with its own code and recipe, plus the finalists' labelling strategy (E8b), as in
downsample-model-search, glue step 4. Their test evaluations are computed and stay unread until the final
evaluation.

### Stage 7: fine-tune with replay (optional)

#### E10. Fine-tune the finalists on a narrower target?

Only when the person has a narrower target that matters more than the rest, and the broad data is still available
to replay. Skip when there is none. If kept, ask the fine-tune questions F1 to F3 of [full-pipeline](full-pipeline.md).

- **Worked example:** in a genomic regression campaign, fine-tuning distilled students with replay gave small gains
  on the narrow target at a small cost on the broad one: distilled students may already be close to what the narrow
  data can teach.

## The glue work

1. **Collect the members**: weights, code, and the recipe each was trained with. Check each loads and reproduces its
   stored validation score within the noise.
2. **Time members and the reference** on the target hardware, interleaved, in the precision of use; the reference
   in its own fastest suitable precision.
3. **Write the store** (stage 2): one file per split, with a manifest naming the members, the combination rule,
   transformations, precision and checksums. Drop rows whose labels are not finite and record how many.
4. **Generate and label the pool** if chosen: in jobs that checkpoint per shard, so an interrupted job continues;
   record the seed.
5. **Set up each student search** (`evoloop init` per band, or per student target): the student code marked as open
   blocks, an evaluator that reads the store (and the pool), times the student against the reference in its job,
   and rejects a design outside its band or limit in the quick check. Tell the writers in `task.md` which
   augmentation is available and what it costs. Add reference rows (`evoloop reference`): the ensemble, the best
   single member, the best member trained on the students' data size, the published model, and the student
   architecture trained from scratch on measured targets alone.
6. **After each search**, choose finalists (E9) and retrain them (stage 6).
7. **Time all finalists together** on the target hardware before any speed claim.

## Checks

| Check | If it fails |
|---|---|
| the ensemble is better than its best member by more than the noise on validation | distilling it gains nothing over distilling the best member: tell the person |
| the stored combined output reproduces the ensemble's validation score | the store is misaligned with the inputs (order, transformation, split): rebuild it |
| the speed reference's measured speed is what it should be on this hardware | a reference timed in an unsuited precision looks slow and makes every student look fast, or the opposite: re-time it |
| most designs of a band are rejected for speed | check the reference's timing first, then the band's edges |
| the best student is better than its from-scratch twin | if not, the ensemble added nothing: check the targets are used |
| a student is better than the ensemble itself | possible, but check for leakage (validation or test examples in the pool or the stored training rows) |
| augmented labels are trustworthy (E8c) | reduce augmentation strength or weight by spread |
| finalists pass the hard limit on the target hardware (E9) | drop and take the next |
| the finalists hold the second metric | report any that do not, beside their score |

## Failure modes

- **A speed reference timed in the wrong precision.** It makes every design look faster or slower than it is, and can
  reject a whole band before any student trains.
- **Live labelling inside a search of many students.** The labelling is paid by every student, often several times
  the training itself.
- **Students that win on the score and lose on a second metric.** A student can match a reference model on the main
  score at many times its speed and still fall short on a second metric the task cares about, such as precision on
  a small set of confirmed positives. Put the second metric beside the score in every table, and offer it as a finalist floor.
- **Augmented inputs paired with measured targets** when the augmentation changes the true label.
- **Choosing finalists from a running search.**
- **Test scores leaking into choices.** Test evaluations stay in `diagnostics.hidden`; members, finalists and the
  fine-tune are chosen on validation.

## Worked examples

- **A genomic regression campaign (many outputs per input).** An ensemble of full retrains from a score search.
  Students distilled from it were better than every single member, though the most accurate ones ran slower than
  the published model; the fastest band's students matched the published model's main metric at many times its
  speed but not its second metric. A stored pool for the finalists paid; live labelling in the search did not.
- **A second genomic regression campaign, repeated in several cell types.** One distilled student architecture was
  the best student in every cell type, and clearly better than the published model.
- **Hypothetical: image classification, 100 classes, a limit of 5,000 images per second on one consumer GPU.**
  Members are combined by averaging logits (E1), stored for 50,000 images x 100 classes, which is small. The goal
  names a limit, so one student under it is searched (E5), not a curve. Random crops and flips keep the class but
  change the members' probabilities, so they are labelled by the ensemble (the second kind); mixup and cutmix change
  the label and must be. A pool of a few copies is cheap at this size. Every finalist is timed on the person's GPU at
  their batch size before retraining (E9).
- **Hypothetical: tabular regression, 2 million rows, CPUs only, gradient-boosted trees and small neural networks.**
  Members are combined by mean and variance (E1). Boosted trees overfit their training rows, so out-of-fold labels
  (E2) are worth their cost if a member trains in minutes. A boosted-tree student cannot use live labelling; its pool
  is an enlarged training set of interpolated and noised rows, sized by a learning curve (E8b), with the
  out-of-distribution check on rows interpolated between distant customers (E8c).
