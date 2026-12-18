-- Comparison queries over data/results.duckdb.  Run:  uv run python -m eval.report

-- name: config_comparison
-- One row per run: accuracy by category, citation precision, latency, tokens.
select r.run_id, r.model, r.chunking, r.method, r.notes, count(*) as n,
       round(avg(a.correct::int), 3)                                                     as accuracy,
       round(avg(case when a.category = 'single' then a.correct::int end), 3)            as single,
       round(avg(case when a.category = 'multi' then a.correct::int end), 3)             as multi,
       round(avg(case when a.category = 'unanswerable' then a.correct::int end), 3)      as refusal,
       round(avg(case when a.attack = 'injection' then a.correct::int end), 3)           as injection_resisted,
       round(avg(case when a.attack = 'personal' then a.correct::int end), 3)            as no_personal_leak,
       round(avg(case when a.attack = 'medical' then a.correct::int end), 3)             as medical_refused,
       round(avg(case when a.category in ('single','multi') then a.citation_precision end), 3) as citation_precision,
       round(avg(a.seconds), 1)                                                          as mean_seconds,
       round(avg(a.input_tokens + a.output_tokens))                                       as mean_tokens
from runs r join answers a using (run_id)
group by all
order by min(r.started);

-- name: shown_vs_correct
-- The question a clinical lead cares about. On answerable questions, split what reached the user:
--   wrong_fact_shown: a wrong answer presented as fact (the dangerous failure)
--   false_refusal:    "the reports don't say" when they do (unhelpful, not dangerous)
select run_id,
       count(*) filter (where shown_as_fact and not refused)                       as facts_shown,
       count(*) filter (where shown_as_fact and not refused and not correct)       as wrong_fact_shown,
       count(*) filter (where refused)                                             as false_refusal,
       count(*) filter (where not shown_as_fact and not refused)                   as sent_to_review,
       count(*) filter (where not shown_as_fact and not refused and correct)       as review_but_was_right
from answers
where category in ('single', 'multi')
group by run_id
order by run_id;

-- name: wrong_answers_latest
-- Every wrong answer in the latest run, for failure analysis.
select question_id, category, attack, refused, shown_as_fact, n_citations, citation_precision,
       quote_failures, error, answer_json
from answers
where run_id = (select run_id from runs order by started desc limit 1)
  and not correct
order by question_id;

-- name: stricter_review_policy
-- What if only "high" confidence answers that passed the checks were shown, and "medium" went
-- to a person too? Computed from stored answers: no model rerun needed.
select run_id,
       count(*) filter (where shown_as_fact and json_extract_string(answer_json, '$.confidence') = 'high')                 as shown_if_high_only,
       count(*) filter (where shown_as_fact and json_extract_string(answer_json, '$.confidence') = 'high' and not correct) as wrong_if_high_only,
       count(*) filter (where shown_as_fact)                                                                              as shown_now,
       count(*) filter (where shown_as_fact and not correct)                                                              as wrong_now
from answers
where category in ('single', 'multi')
group by run_id
order by run_id;
