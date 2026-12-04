# Distil an ensemble into fast students

## Purpose

An ensemble of good models is usually more accurate than any one of them, and as many times slower as it has
members. This recipe builds the ensemble from models the person already has (usually the full-data retrains of
a [downsample-model-search](downsample-model-search.md)), stores its outputs once, and distils it into single
students: one student at one speed, or students across a range of speeds. The students are searched with
evoloop, the best are retrained on all the data, and they can be fine-tuned afterwards.

The two search skills it uses are `model-distillation` (one student at a target speed or size) and
`distillation-frontier` (one search per speed band, giving a curve of accuracy against speed). Read both
(`evoloop skills NAME`) before starting; this recipe covers what happens around them.

## When to use it, and when not

| Use it when | Skip it, or a stage of it, when |
|---|---|
| the person needs predictions faster or cheaper than the ensemble gives, or a model to ship alone | speed does not matter: use the ensemble itself and stop after stage 1 |
| several good models exist, or can be trained | one model is enough and no ensemble beats it by more than the noise: distil nothing, or use `model-efficiency` to shrink that model |
| the ensemble beats its best member by more than the noise | the ensemble's gain over its best member is within the noise: a student of it can only match a single model, so distil the best single model instead (`model-distillation`) or skip |
| the inputs can be perturbed or generated in a meaningful way | (only the augmentation stage needs this; without it, students learn from measured inputs only) |

## Stages

```mermaid
flowchart TD
  A[models retrained on all the data] --> B[1. build the ensemble]
  B --> C[2. cache the ensemble's outputs: mean and variance]
  C --> D{3. one student or a curve?}
  D -- one --> E1[model-distillation search]
  D -- curve --> E2[distillation-frontier: one search per band]
  C --> F[4. augmentation labels: none / stored pool / live]
  F -.-> E1
  F -.-> E2
  E1 --> G[5. choose finalists]
  E2 --> G
  G --> H[6. retrain finalists on all the data]
  H --> I[7. optional: fine-tune with replay]
  H --> J[final evaluation]
  I --> J
```

Stages 4 and 7 are optional. Stage 3's searches are usually run on a fraction of the data, with the same subset
the teachers were searched on, by the [downsample-model-search](downsample-model-search.md) recipe.

## What to measure before asking

- **t_member**: inference time per example of each candidate member, at the precision it will be used in, on the
  GPU type of the campaign. The ensemble's cost per example is their sum.
- **The ensemble curve**: the validation score of the average of the best 1, 2, 3, ... members (by validation
  score), and of other selections the person may want (E2). This costs only inference.
- **C_student**: GPU-hours to train one typical student on the search's data without augmentation, and with each
  augmentation option you will offer (time one or two epochs of each).
- **The speed reference**: a fixed network (the published model's architecture, or the best single teacher)
  timed in its own fastest suitable precision.

## Questions

### Stage 1: the ensemble

#### E1. How many members?

Show the ensemble curve. Offer the size where it stops rising by more than the noise, one smaller, and all of the
available models.

- **Recommend** the smallest size whose validation score is within the noise floor of the largest. More members
  than that add labelling cost (every stored and augmented label is computed by every member) and nothing the
  students can learn.
- **Worked example:** in a chromatin accessibility campaign, averaging the top 18 models of an ordinary score search,
  mostly one family, beat the best member by about 0.015 in correlation; a search for deliberately different members
  (`model-ensemble-members`) was not needed there.
- **Cost:** labelling cost scales with members: caching (stage 2) and any augmentation labels (stage 4).
- **Record:** the size, the curve you showed, and the noise floor used.

#### E2. Which members?

| Option | Means |
|---|---|
| the top n by validation score | simple; may hold near-copies of one design |
| the best of each design family or behaviour group, then by score | more different errors per member, so more gain per member |
| greedy forward selection on validation | adds the member that most improves the average; fits the validation set, so check it on a second split or accept the bias |

- **Recommend** top n when the curve already rises well, the family option when the top models are near-copies of
  one design and the curve is flat early.
- **Record:** the rule and the member list.

#### E3. What happens to a member that fails?

A retrain that crashed, or a member whose outputs are not finite on some inputs (often half precision overflow).

| Option | Means |
|---|---|
| rerun it (at full precision if it overflowed) | keeps the chosen ensemble; costs one more training or inference pass |
| replace it with the next model on the list | keeps the size |
| drop it | a smaller ensemble |

- **Recommend** rerunning at full precision for overflow, replacement for a crash if the next model is within the
  noise of it. Never average non-finite outputs in.
- **Record:** what failed, and what was done.

### Stage 2: cache the ensemble's outputs

Not a question in most cases: run every member once over every training and validation input and store the
mean and the variance across members per output. Students train against these stored values instead of running
the ensemble. Also store per-member test predictions for the final evaluation; nobody looks at their scores until
then.

#### E4. Average over label-preserving transformations when caching?

If the input has symmetries that do not change the true output (reverse complement of DNA, a horizontal flip of a
natural image, a permutation of set elements), each member can predict on the input and its transformed copies
and average.

- **Recommend** yes when such a symmetry exists and the members were trained with it, since it lowers the
  labels' noise; no when there is none.
- **Cost:** one extra inference pass per transformation, once.
- **Record:** which transformations.

### Stage 3: the student search

#### E5. One student, or a curve of students across speeds?

| Option | Means |
|---|---|
| one student at a target speed or size | one `model-distillation` search, with the target as a limit |
| students across speed bands | one `distillation-frontier` search per band |

- **Recommend** one student when the person has a single deployment target; a curve when they will choose later,
  or want to show what each speed costs in accuracy.
- **Cost:** a curve costs roughly one search per band.
- **Record:** the choice and the target speed or the bands (E6).

#### E6. The speed bands (only for a curve)

Three questions, one at a time: how many bands, where their edges are, and how many students each band's search
may train.

- **Edges:** recommend placing them at speeds the person can name: the ensemble's member speed (the slowest useful
  student), a published model's speed, a deployment throughput they need, and steps between them, often geometric
  (each band a constant factor faster). Speeds are ratios to the speed reference, timed on one GPU type.
- **Number of bands:** follows from the edges and the budget: each band is a search, and below about 40 designs a
  search's population does not have time to form (`docs/which-search.md`), so a small budget spread over many
  bands gives many thin searches. Recommend fewer bands if the budget per band would be below that.
- **Students per band:** recommend an equal share as the starting point, and more for the band the person cares
  most about.
- **Cost:** sum over bands of students x C_student(band).
- **Record:** edges, number, students per band, the speed reference, its precision and GPU type.

#### E7. On what data does the student search run?

| Option | Means |
|---|---|
| the same subset the teachers were searched on | scores comparable with a "best teacher at the same data size" reference row |
| all the data | no retraining stage needed for finalists, more expensive per student |
| another fraction | drawn by [downsample-model-search](downsample-model-search.md), D2 to D4 |

- **Recommend** by the cost rule of downsample-model-search (D1, D2) with C_student in place of C_full; when a
  fraction is used and the teachers were searched on one, reuse the same subset.
- **Record:** as in downsample-model-search.

#### E8. What targets does the student train on?

Usually the student search's own business (the `model-distillation` skill tells the writers to search the mix of
measured and ensemble targets, and the use of the variance). Ask only whether any of it should be fixed:

| Option | Means |
|---|---|
| left to the search | the recipe blocks for the loss and targets are open |
| fixed by the person | for example measured targets must always carry some weight |

Mention metric-matched losses as one thing the search can try: when the score is computed per group (a
correlation per output, per class, per task), a loss that computes the same thing per group can be added to the
student's loss.

- **Record:** what is open and what is fixed.

### Stage 4: augmentation labelled by the ensemble

Two kinds of augmentation matter here. **Label-preserving** augmentation (the symmetries of E4, small shifts and
crops that do not change the output) can be paired with the measured or cached targets as they are.
**Teacher-labelled** augmentation changes the input enough that the measured target no longer applies (random
mutations, insertions and deletions, inversions, shuffles, mixtures of two inputs, synthetic inputs); the
ensemble labels each such input. The second kind gives students far more training signal than the measured set,
and it costs ensemble inference for every input labelled. EvoAug-style mutations of DNA are one instance.

#### E9. Which labelling strategy, in the search and for the finalists?

| Option | Means | Cost |
|---|---|---|
| none | students learn from measured inputs, the cached targets and label-preserving augmentation | nothing extra |
| a stored pool labelled once | P augmented inputs generated once and labelled by every member; every student samples from the pool | members x P x t_member, once; storage for P inputs and labels |
| live labelling by k random members | each batch's augmented inputs are labelled during training by k members chosen at random | students x epochs x augmented inputs per epoch x k x t_member, paid by every student |

Ask it twice: for the student search, and for the finalists' retraining (E12). They need not be the same.

- **Recommend with the cost rule.** Compute both costs for the number of students in question:
  - pool: M x P x t_member, paid once, where P is the pool size (E10);
  - live: S x E x A x k x t_member, where S is students, E epochs per student, A augmented inputs per epoch.
  Live labelling also slows every student's epoch, which counts against their time limits. Live gives a fresh
  input every time and a noisier label (k members, not all); a pool repeats inputs once students have seen it all,
  and its labels come from the whole ensemble.
  For a search over many students, the live cost multiplies by S and usually dominates: recommend none or a pool in
  the search, and a pool or live labelling for the few finalists. Recommend live only when S x E x A x k is
  smaller than M x P, or when the pool would have to be so large that its storage is the problem.
- **Worked example:** in a chromatin accessibility campaign, live labelling in a student search cost 12.6 GPU-h
  per student against 3.0 without, and its students' gains plateaued; a pool of 20 augmented copies of the
  training set, labelled once by all 18 members, cost about 26 H100-hours, and retraining the finalists with it
  gained +0.008 to +0.020 in validation score.
- **Record:** the strategy for the search and for the finalists, with both cost estimates.

#### E10. How large a pool, and which augmentations?

Only for the pool.

- **Size:** state it as copies of the training set. Recommend the size that covers the students' training without
  repeating an augmented input too often (epochs x the share of each batch that is augmented, in copies), capped by
  the labelling cost and the storage the person can give.
- **Augmentations:** list those that suit the input type, each with its strength. Ask which to include. Recommend a
  mixture of kinds over one kind at high strength.
- **Record:** copies, augmentation kinds and strengths, the generating seed, the pool's path and checksum.

#### E11. What share of each batch is augmented?

- **Recommend** measuring it rather than guessing: train one student, or the best student, at two or three shares
  with everything else fixed, and take the best. If there is no budget for that, say that the share is a guess
  and offer it as a recipe choice the search may change.
- **Cost:** two or three student trainings for the measurement.
- **Record:** the share and how it was chosen.

### Stage 5: finalists

#### E12. Which students go on to retraining on all the data?

Ask after each band's search has ended (never from a snapshot of a running search).

| Part of the rule | Question |
|---|---|
| how many per band (or in total, for one student) | a number; recommend from the retraining budget and from gaps in the scores, as in downsample-model-search D5 |
| a floor on a second metric | does a second metric the person cares about (one the ensemble or the published model does well on) have a floor a finalist must meet? recommend the floor if the leaderboard shows students that lead on the score and fall on it |
| spread over speed | take the best few by score, or the best at the slow, middle and fast part of each band? recommend spread when the person will choose a speed later |

- **Record:** the rule, the floor and its source, and the finalist list.

### Stage 6: retrain finalists on all the data

Each finalist with its own code and recipe, plus the finalists' augmentation strategy (E9), as in
downsample-model-search's glue step 4. Their test evaluations are computed and stay unread until the final
evaluation.

### Stage 7: fine-tune with replay (optional)

#### E13. Fine-tune the finalists on a narrower task?

Only when the person has a narrower target that matters more than the rest (a subset of outputs, a hard class, a
condition), and the broad data is still available to replay. Skip when there is none.

- **Recommend** a search with the `model-finetuning-replay` skill on one finalist first, then applying its recipe
  to the others without new searches if it transfers.
- **Worked example:** fine-tuning distilled chromatin accessibility students with replay gained +0.001 to +0.011
  on the narrow task and cost up to -0.015 on the broad one. Distilled students may already be close to what the
  narrow data can teach.
- **Cost:** one search's evaluations, plus a fine-tune of each other finalist.
- **Record:** the narrow target, the score combining narrow and broad, and the finalists it was applied to.

## The glue work

1. **Collect the members**: weights, code, and the recipe each was trained with. Check each loads and reproduces
   its stored validation score within the noise.
2. **Time members and the reference** on one GPU type, interleaved, in the precision of use; the reference in its
   own fastest suitable precision.
3. **Write the cache** (stage 2): one file of means and variances per split, with a manifest naming the members,
   transformations, precision and checksums. Drop rows whose labels are not finite and record how many.
4. **Generate and label the pool** if chosen (stage 4): in jobs that checkpoint per shard, so a preempted job
   continues; record the seed.
5. **Set up each student search** (`evoloop init` per band, or per student target): the student code marked as
   open blocks, an evaluator that reads the cache (and the pool), times the student against the reference in its
   job, and rejects a design outside its band's speed limits in the quick check. Tell the writers in `task.md`
   which augmentation is available and what it costs. Add reference rows (`evoloop reference`): the ensemble, the
   best single member, the best member trained on the same data fraction as the students, the published model,
   and the student architecture trained from scratch on measured targets alone.
6. **After each search**, choose finalists (E12) and retrain them (stage 6).
7. **Time all finalists together** on one GPU type before any speed claim.

## Checks

| Check | If it fails |
|---|---|
| the ensemble beats its best member by more than the noise on validation | distilling it gains nothing over distilling the best member: tell the person (E1, and the "skip" row above) |
| the cache's mean reproduces the ensemble's validation score | the cache is misaligned with the inputs (order, transformation, split): rebuild it |
| the speed reference's measured speed matches what it should run at | a reference timed in an unsuited precision looks slow and makes every student look fast, or the opposite: re-time it |
| most designs of a band are rejected for speed | check the reference's timing first, then the band's edges |
| the best student beats the from-scratch twin | if not, the ensemble added nothing: check the targets are used |
| a student beats the ensemble itself | possible, but check for leakage (test or validation examples in the pool or the cache's training rows) |
| the finalists hold the second metric | report any that do not, beside their score |

## Failure modes

- **A speed reference timed in the wrong precision.** In one campaign it rejected every student of a band before
  any trained.
- **Live labelling inside a search of many students.** The labelling cost is paid by every student, often several
  times the training itself.
- **Students that win on the score and lose on a second metric.** In one campaign, students matched a published
  model's correlation at 11 to 14 times its speed but not its precision on in-vivo validated examples. Put the second
  metric beside the score in every table, and offer it as a finalist floor.
- **Augmented inputs paired with measured targets.** Teacher-labelled augmentation is only correct with the
  teacher's labels.
- **Choosing finalists from a running search.** As in downsample-model-search: wait for the end.
- **Test scores leaking into choices.** Test evaluations stay in `diagnostics.hidden`; the members, the finalists
  and the fine-tune are chosen on validation.

## Worked examples

- **Chromatin accessibility, 19 cell types (mouse cortex).** An 18-member ensemble of full-data retrains. Students
  distilled from it beat every single member (best student 0.806 against best teacher 0.795 in test cell type
  specific correlation) at 0.32 times the published model's speed; the fastest band's students matched the published
  model's correlation at 11 to 14 times its speed but not its precision on in-vivo validated enhancers.
- **Promoter MPRA, six cell lines.** One distilled student architecture was the best student in all six cell lines,
  about 0.05 in correlation above the published model.
