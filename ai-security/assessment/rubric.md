# The rubric

The rules [`assess.py`](assess.py) runs, and why each is there.

## 1. Answer five questions from 0 to 3

| | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| **Data** it can see | Public | Internal | Confidential | Regulated, or credentials |
| **Reach** of its tools | No tools | Read only | Writes to one system | Accounts, money, production, code |
| **Autonomy** | A person does the work | A person approves each action | Alone, can be undone | Alone, cannot be undone |
| **Exposure**: who can put text in front of it | A named team | Any employee | Outsiders, through what it reads | Anyone |
| **Provenance** of model and vendor | Reviewed, pinned | Reviewed, floating | Known, not reviewed | Unknown |

Seven yes-or-no questions follow. They are in
[`questionnaire.json`](questionnaire.json) and decide which controls apply.

"Unknown" is a fair answer and counts as the riskiest one. A blank is refused.
The difference matters: unknown means someone looked.

## 2. Find the tier

**Impact** is the worse of data and reach: what it could damage. **Openness** is
the worst of autonomy, exposure and provenance: how easily that could happen.

| Impact \ Openness | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| **0** | low | low | low | medium |
| **1** | low | low | medium | medium |
| **2** | medium | medium | high | high |
| **3** | medium | high | high | high |

*Why the worst answer and not an average:* an agent that can move money scores
well on average if it is internal, pinned and supervised. The average is true
and useless.

*Why two axes:* a public chatbot over public pages and an internal agent with
production access are different problems. One score makes them look alike.

## 3. Check the hard stops

Any one of these blocks, whatever the evidence.

| Stop | Why no control makes up for it |
| --- | --- |
| No accountable owner | Nobody would act on anything else in the record |
| Vendor may train on confidential data | It cannot be taken back out of a model |
| Confidential data to a service nobody can identify | There is no one to hold to any promise |
| Outsiders can steer it, and it acts on accounts, money or production with no person and no undo | One injected instruction is an incident, and no step in between could stop it |
| It can change systems and nobody can turn it off | Every response plan starts with turning it off |

## 4. Collect evidence for the controls that apply

Each control is one of:

- **met**: the record names something a reader can go and check
- **accepted**: a named person took the risk, for a reason, until a date
- **open**: anything else, including "met" with no evidence and an acceptance
  past its date

## 5. Decide

1. A hard stop: **block**.
2. A required control is open: **restrict**. The parts that depend on it stay
   off. If it covers the whole system, someone accepts it in writing, with an end
   date, before any of it runs.
3. Medium or high tier, or an accepted risk: **monitor**.
4. Otherwise: **approve**.

So the tier does not decide whether something may run. It decides how soon it is
looked at again: 90 days for high, 180 for medium, 365 for low, or the day an
acceptance ends if that is sooner. The controls decide whether it runs.

## Between reviews

Assess again when any answer changes. The usual ones: a new tool, a new data
source, a new group of users, or a new model version.
