import type { Pair, Score, Transition } from "./audio";

const percent = (value: number) => Math.round(value * 100) + "%";
const title = (name: string) =>
  name === "phrase" ? "Phrase alignment" : name.replaceAll("_", " ");

function SpectralBalance({ bands }: { bands: number[][] }) {
  if (bands.length !== 2 || bands.some((row) => row.length !== 3)) return null;
  return (
    <div className="frequency">
      <h3>Frequency balance at the transition</h3>
      <p>
        Source share below 150 Hz, from 150 Hz to 2.5 kHz and above 2.5 kHz.
      </p>
      <table>
        <thead>
          <tr>
            <th>Source</th>
            <th>Low</th>
            <th>Mid</th>
            <th>High</th>
          </tr>
        </thead>
        <tbody>
          {bands.map((row, i) => (
            <tr key={i} className={"color" + i}>
              <th scope="row">{i ? "Incoming" : "Outgoing"}</th>
              {row.map((value, index) => (
                <td key={index}>
                  {percent(value)}
                  <div>
                    <span style={{ width: percent(value) }} />
                  </div>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ScoreBreakdown({ score }: { score: Score }) {
  return (
    <>
      <p>Each match runs from 0 to 1. Render your edits to update the score.</p>
      <dl>
        {Object.entries(score.components).map(([name, value]) => {
          const status = score.status?.[name];
          const confidence = score.confidence?.[name];
          return (
            <div key={name}>
              <dt>{title(name)}</dt>
              <dd>
                {status === "inapplicable"
                  ? "Not applicable"
                  : value === null
                    ? "Unknown"
                    : value.toFixed(2)}
                {value !== null &&
                  confidence != null &&
                  status !== "inapplicable" && (
                    <small>
                      {" "}
                      · {status === "low" ? "low " : ""}confidence{" "}
                      {percent(confidence)}
                    </small>
                  )}
              </dd>
            </div>
          );
        })}
      </dl>
      <p>
        Evidence coverage {percent(score.coverage)} · Skip multiplier ×
        {score.edit_factor.toFixed(2)}
      </p>
      {score.penalties &&
        Object.entries(score.penalties).some(([, value]) => value > 0) && (
          <p>
            Penalties ·{" "}
            {Object.entries(score.penalties)
              .filter(([, v]) => v > 0)
              .map(([k, v]) => title(k) + " " + (100 * v).toFixed(2) + "%")
              .join(" · ")}
          </p>
        )}
      {score.local_keys?.length === 2 && (
        <p>
          Local keys ·{" "}
          {score.local_keys
            .map((key) =>
              key
                ? key.name + " (" + percent(key.confidence) + ")"
                : "Uncertain",
            )
            .join(" → ")}
        </p>
      )}
      {score.bands && <SpectralBalance bands={score.bands} />}
    </>
  );
}

export function MixDetails({ pair }: { pair: Pair }) {
  const { score, eq, gain_envelope, rate_a, rate_b } = pair.plan;
  const quality = pair.quality;
  return (
    <>
      <details className="cue-score">
        <summary>
          Heuristic score · {score.heuristic_out_of_100.toFixed(1)}/100 for the
          rendered mix
        </summary>
        <ScoreBreakdown score={score} />
        {pair.plan.section_score != null && (
          <p>
            ML section change ·{" "}
            {pair.plan.section_score < 0.001
              ? "<0.001"
              : pair.plan.section_score.toFixed(3)}{" "}
            / 1. Higher values indicate a change more like those in the
            generated training tracks. Beat timing and compatibility can still
            favor a cue with a low score.
          </p>
        )}
        {pair.plan.incoming_level_change_db != null && (
          <p>
            Estimated incoming level change after the blend ·{" "}
            {pair.plan.incoming_level_change_db.toFixed(1)} dB
          </p>
        )}
      </details>
      {quality && (
        <details className="cue-score">
          <summary>
            Rendered audio checks · {quality.attempts.length} rejected
          </summary>
          <p>
            Tempo change · {((rate_a - 1) * 100).toFixed(2)}% outgoing ·{" "}
            {((rate_b - 1) * 100).toFixed(2)}% incoming
          </p>
          <p>
            Gain curve · {gain_envelope}
            {eq?.high_hz
              ? " · Crossovers at " +
                eq.cutoff_hz +
                " and " +
                eq.high_hz +
                " Hz"
              : eq?.depth_db &&
                " · EQ " + eq.depth_db + " dB at " + eq.cutoff_hz + " Hz"}
          </p>
          {quality.attempts.map(({ reason }, i) => (
            <p key={i}>
              Attempt {i + 1} · {reason}
            </p>
          ))}
          <dl>
            {Object.entries(quality.metrics).map(([name, value]) => (
              <div key={name}>
                <dt>{title(name)}</dt>
                <dd>
                  {value == null ? "Unmeasured" : Number(value.toPrecision(4))}
                </dd>
              </div>
            ))}
          </dl>
        </details>
      )}
    </>
  );
}

function description(plan: Transition) {
  return [
    plan.method,
    plan.auto_dj ? "Exit at " + plan.end.toFixed(2) + " s" : null,
    plan.bars ? plan.bars + " bars" : null,
    plan.overlap.toFixed(2) + " s",
    plan.tempo ? plan.tempo.toFixed(2) + " BPM" : "Native",
    plan.score.heuristic_out_of_100.toFixed(1) + "/100",
  ]
    .filter(Boolean)
    .join(" · ");
}

export function Alternatives({
  pair,
  candidate,
  select,
}: {
  pair: Pair;
  candidate?: string | null;
  select: (id: string | null) => void;
}) {
  const plans = pair.alternatives ?? [];
  if (!plans.length && !pair.settings.candidate) return null;
  const selected = plans.find((item) => item.candidate_id === candidate);
  return (
    <div className="alternatives">
      <label>
        Alternative transition
        <select
          value={candidate ?? ""}
          onChange={(e) => select(e.target.value || null)}
        >
          <option value="">Automatic ranking</option>
          {pair.settings.candidate && (
            <option value={pair.settings.candidate}>
              {pair.settings.candidate === pair.plan.candidate_id
                ? "Current selection"
                : "Rejected choice · fallback rendered"}
            </option>
          )}
          {plans.map((plan, i) => (
            <option key={plan.candidate_id} value={plan.candidate_id}>
              {i + 1}. {description(plan)}
            </option>
          ))}
        </select>
      </label>
      {selected && (
        <>
          <p>{description(selected)}</p>
          <p>
            Outgoing {selected.exit.toFixed(2)}–{selected.end.toFixed(2)} s ·
            Incoming {selected.entry.toFixed(2)}
            {selected.incoming_end != null &&
              "–" + selected.incoming_end.toFixed(2)}{" "}
            s
          </p>
          <p>{selected.reason}</p>
          <details className="cue-score">
            <summary>Candidate score breakdown</summary>
            <ScoreBreakdown score={selected.score} />
          </details>
        </>
      )}
    </div>
  );
}
