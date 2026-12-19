# Study lane: security engineering, one level down

Study guides for senior security engineering and architecture interviews,
written so anyone learning the same topics can use them on a laptop with
no budget. Each guide explains one mechanism at the level of real fields,
flags and API calls, links its sources with the date they were checked,
and ends with an exercise against a synthetic target.

Everything here is written from public documentation and the labs in this
repository. Nothing comes from an employer's environment.

## Who it is for

- You are preparing for a security interview and want to answer past the
  buzzword.
- You are learning a topic and want the mechanism, how it is attacked,
  and how to prove a control works, in one place.

## Reading order

1. [How to answer one level down](answer-method.md): the five-part answer
   shape, the "could this check have failed?" habit, how to say where your
   experience ends, a proof map and a scoring rubric. Every other guide
   assumes it.
2. The mechanics guides, below, in any order.

## What is here

| Guide | Status |
| --- | --- |
| [answer-method.md](answer-method.md) | written |
| mechanics guides, one per topic | planned |
| a question bank by lane, with follow-ups and a rubric | planned |
| a one-page sheet of the facts most often got wrong | planned |
| flashcards, with an Anki import file | planned |
| AI platform controls: what each does and how it fails | planned |

The first mechanics guides planned, in order: how a pod gets AWS
permissions; tracing a principal's effective access in AWS; rolling out a
cluster-wide policy safely; Kubernetes RBAC attack paths; agent tool
authorization; RAG tenant isolation; prompt injection. A guide is linked
here only once it exists.

## How the guides connect to the rest of the repository

- The worked examples come from the [lab journal](../../lab-journal/),
  where each result is recorded as it happened, failures included.
- The AI guides build on the two tested controls in
  [`ai-security/`](../../ai-security/).
- The habit every guide uses, checking that a check can fail, is written
  up in [Controls that fail silently](../silent-failure-patterns.md).
- For the U.S. federal compliance stack, see the
  [Federal HACS study set](../federal-hacs/).

## The template every mechanics guide follows

1. The one-line answer: what you would say first if asked out loud.
2. Mental model: the parts, how the request or credential flows, and
   where the trust boundaries are, with a diagram.
3. Step by step: the real names of the API calls, fields and settings.
4. How it gets attacked: four to six paths, each with the setting that
   allows it and how you would detect it.
5. Controls in layers: the exact setting, its tradeoff, and how to prove
   it works.
6. Try it: an exercise with its commands and real output, then broken on
   purpose so the test or alert fails.
7. Check yourself: five questions, answers folded away.
8. Common wrong answers: what sounds right but is not.
9. Sources, each with the date checked.
