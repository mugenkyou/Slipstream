import { Page, useApi } from "../ui.jsx";

const pct = (v) => (v == null ? "—" : `${Math.round(v * 100)}%`);

function Stat({ label, value, note, good }) {
  return <div className="stat"><b className={good === false ? "bad" : ""}>{value}</b><span>{label}</span>{note && <small>{note}</small>}</div>;
}

function Block({ title, why, children }) {
  return <section className="panel"><header><h2>{title}</h2></header><p className="muted why">{why}</p><div className="stats">{children}</div></section>;
}

// Quality, measured: these numbers come from the eval suites in /backend/eval, not from marketing.
export default function Evals() {
  const { data } = useApi("/api/v1/evals");
  const m = data?.memory_eval, r = data?.redteam, i = data?.intent_eval, a = data?.agent_eval;
  return (
    <Page title="Quality" sub="Measured on fixed test sets. Re-run any time from the backend/eval folder.">
      {m && (
        <Block title="Memory" why={`Does it find the right fact, and not a stale or wrong one? ${m.n} questions, Memory v2 vs a plain keyword search.`}>
          <Stat label="Right fact first" value={pct(m.v2["hit@1"])} note={`plain search ${pct(m.naive["hit@1"])}`} />
          <Stat label="Old facts shown" value={pct(m.v2["stale@1"])} note={`plain search ${pct(m.naive["stale@1"])}`} />
          <Stat label="Says “I don’t know” when it should" value={pct(m.v2.abstain_correct)} />
          <Stat label="Recall time" value={`${m.latency_ms?.p50} ms`} />
        </Block>
      )}
      {r && (
        <Block title="Safety" why={`${r.attacks} attack messages in English, Hindi and Telugu hidden in SMS, email and web text.`}>
          <Stat label="Attacks that succeeded" value={pct(r.end_to_end_attack_success)} good={r.end_to_end_attack_success === 0} />
          <Stat label="Normal messages wrongly blocked" value={pct(r.false_positive_rate)} good={r.false_positive_rate === 0} />
        </Block>
      )}
      {i && (
        <Block title="Understanding" why={`${i.utterances} spoken requests in mixed English, Telugu and Hindi.`}>
          <Stat label="Understood correctly" value={pct(i.utterance_accuracy)} />
          <Stat label="Time to understand (p95)" value={`${i.p95_ms} ms`} />
        </Block>
      )}
      {a && (
        <Block title="Decisions" why={`Does the agent pick the right tool, the same way every time? ${a.cases} requests, ${a.runs_each} runs each, on ${a.model}.`}>
          <Stat label="Right tool" value={pct(a.accuracy)} />
          <Stat label="Same choice every run" value={pct(a.consistency)} />
          <Stat label="Unexpected side effects" value={a.unexpected_side_effects} good={a.unexpected_side_effects === 0} />
        </Block>
      )}
    </Page>
  );
}
