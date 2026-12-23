CREATE TABLE learning_evidence (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, student TEXT NOT NULL, source TEXT NOT NULL CHECK(source IN ('real','simulated')),
  sid TEXT NOT NULL, event_id TEXT NOT NULL,
  task_instance TEXT NOT NULL, skill TEXT NOT NULL, concept TEXT NOT NULL,
  kind TEXT NOT NULL, data_json TEXT NOT NULL, occurred INTEGER NOT NULL,
  expires INTEGER NOT NULL, extractor_version INTEGER NOT NULL,
  invalidated INTEGER, CHECK(expires > occurred),
  UNIQUE(owner,student,source,sid,event_id,concept,kind)
);
CREATE INDEX evidence_replay ON learning_evidence
  (owner,student,source,skill,concept,occurred,seq);
CREATE UNIQUE INDEX one_grade_per_task ON learning_evidence
  (owner,student,source,sid,task_instance,concept) WHERE kind='assessment';
CREATE INDEX evidence_gc ON learning_evidence(expires);
CREATE TABLE learner_state (
  owner TEXT NOT NULL, student TEXT NOT NULL, source TEXT NOT NULL CHECK(source IN ('real','simulated')),
  skill TEXT NOT NULL, concept TEXT NOT NULL, facet TEXT NOT NULL,
  value_json TEXT NOT NULL, revision INTEGER NOT NULL,
  updated INTEGER NOT NULL, expires INTEGER NOT NULL,
  PRIMARY KEY(owner,student,source,skill,concept,facet)
);
CREATE TABLE review_plan (
  owner TEXT NOT NULL, student TEXT NOT NULL, source TEXT NOT NULL CHECK(source IN ('real','simulated')),
  skill TEXT NOT NULL, concept TEXT NOT NULL, due INTEGER NOT NULL,
  stage INTEGER NOT NULL CHECK(stage BETWEEN 0 AND 3),
  state TEXT NOT NULL CHECK(state IN ('due','offered','done','snoozed')),
  offer_id TEXT UNIQUE, lease_until INTEGER, revision INTEGER NOT NULL,
  PRIMARY KEY(owner,student,source,skill,concept)
);
CREATE INDEX review_due ON review_plan(owner,student,source,state,due);
CREATE TABLE coach_offer (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, student TEXT NOT NULL, source TEXT NOT NULL CHECK(source IN ('real','simulated')),
  sid TEXT NOT NULL, task_instance TEXT NOT NULL,
  event_id TEXT NOT NULL, strategy TEXT NOT NULL, policy_version TEXT NOT NULL,
  reason TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN
  ('pending','shown','accepted','dismissed','expired','cancelled')),
  created INTEGER NOT NULL, expires INTEGER NOT NULL, shown INTEGER,
  outcome TEXT CHECK(outcome IN ('success','failure','unknown')),
  UNIQUE(owner,student,source,sid,event_id)
);
CREATE UNIQUE INDEX one_offer_per_task ON coach_offer(owner,student,source,sid,task_instance)
  WHERE status IN ('pending','shown','accepted','dismissed') OR shown IS NOT NULL;
CREATE INDEX offer_budget ON coach_offer(owner,student,source,created);
