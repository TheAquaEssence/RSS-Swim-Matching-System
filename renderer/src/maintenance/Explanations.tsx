import { useState } from "react";
import * as api from "../api/generated";
import { useNavigation } from "../navigation";
import { Button } from "../ui/Button";
import { EmptyState, Notice, Page, Summary } from "../ui/Page";
import { facts, members, names, needsReview, origin, score, slot } from "./results";
import { count, Facts, matches, Panel, ReadStatus, RecordList, Search, Split, styles, Table, useSnapshot } from "./shared";

export const EXPLANATIONS = "explanations";
const PARTS = [
  ["primary_color", "Primary color"], ["secondary_color", "Secondary color"],
  ["primary_style", "Primary style"], ["secondary_style", "Secondary style"],
] as const;

function Parts({ label, parts }: { label: string; parts: api.ScoreParts }) {
  const rows = PARTS.map(([key, name]) => [name, parts.detail[key]] as const).filter(([, part]) => part);
  if (!rows.length) return <p>{label}: the preferences needed for a score are missing.</p>;
  return (
    <Table label={label} columns={["Instructor", "Value", "Swimmer's choice"]}>
      {rows.map(([name, part]) => (
        <tr key={name}>
          <td>{name}</td>
          <td>{part?.label}</td>
          <td>{part?.rank == null ? "Not ranked" : `${part.rank} of ${part.of}`}</td>
        </tr>
      ))}
    </Table>
  );
}

function Decision({ run, index, match, onClose, onReload, onMove }: {
  run: string;
  index: number;
  match: api.RecordedMatch;
  onClose: () => void;
  onReload: () => void;
  onMove: Readonly<Record<"previous" | "next", (() => void) | undefined>>;
}) {
  const request = { path: { idx: index }, query: { run } };
  const detail = useSnapshot(EXPLANATIONS, `decision ${run} ${index}`, (signal) => api.decision(request, signal));
  const others = useSnapshot(EXPLANATIONS, `alternatives ${run} ${index}`, (signal) => api.decisionAlternatives(request, signal));
  const outdated = [detail, others].some(({ error }) => error?.kind === "outdated");
  const { breakdown, legacy_scoring: older } = detail.data ?? {};
  const people = members(match);
  return (
    <Panel
      title={names(match)}
      subtitle={people.map(({ id }) => id).join(" and ")}
      onClose={onClose}
      footer={(
        <>
          <Button unavailable={onMove.previous ? undefined : "This is the first booking."} onClick={onMove.previous}>Previous</Button>
          <Button unavailable={onMove.next ? undefined : "This is the last booking."} onClick={onMove.next}>Next</Button>
        </>
      )}
    >
      {outdated && (
        <Notice tone="warning" action={<Button onClick={onReload}>Show the latest run</Button>}>
          <p>A newer run replaced these results.</p>
        </Notice>
      )}
      <Facts items={[
        ["Instructor", <>{match.instructor_name || "Unnamed"} <code>{match.instructor_id}</code></>],
        ["Compatibility when matched", score(match.compatibility_score)],
        ["Matched by", origin(match.match_type)],
        ...(match.review_label ? [["Review", match.review_label] as const] : []),
        ...(match.continuity_dispute ? [["Continuity", "Disputed"] as const] : []),
        ...(slot(match) ? [["Lesson", slot(match)] as const] : []),
      ]} />
      {match.reason && <p>{match.reason}</p>}
      {match.flags && match.flags.length > 0 ? (
        <section className={styles.section}>
          <h3>Check before finalizing</h3>
          <ul className={styles.bullets}>
            {match.flags.map((flag) => (
              <li key={flag.code ?? flag.title}>
                <strong>{flag.title ?? flag.code}</strong>
                {flag.description && <p>{flag.description}</p>}
                {flag.review_action_label && <p>{flag.review_action_label}</p>}
              </li>
            ))}
          </ul>
        </section>
      ) : match.flag_summary && <p>{match.flag_summary}</p>}
      {match.member_review && match.member_review.length > 1 && (
        <Table label="Each swimmer" columns={["Swimmer", "Compatibility", "Review"]}>
          {match.member_review.map((item) => (
            <tr key={item.swimmer_id}>
              <td>{people.find(({ id }) => id === String(item.swimmer_id))?.name ?? item.swimmer_id}</td>
              <td>{score(item.score)}</td>
              <td>{item.label}. {item.action}</td>
            </tr>
          ))}
        </Table>
      )}
      <section className={styles.section}>
        <h3>Score breakdown</h3>
        {!outdated && <ReadStatus of={detail} subject="the score breakdown" />}
        {older && <Notice tone="warning"><p>This run used earlier scoring rules. The breakdown is recalculated with the current rules and can differ from the recorded score.</p></Notice>}
        {detail.data && (!breakdown || breakdown.profile_missing ? (
          <p>The profiles for this booking were not kept, so there is no breakdown. The recorded details above still apply.</p>
        ) : breakdown.member_scores ? breakdown.member_scores.map((parts, at) => (
          <Parts key={people[at]?.id ?? at} label={people[at]?.name ?? `Swimmer ${at + 1}`} parts={parts} />
        )) : <Parts label={people[0]?.name ?? "Swimmer"} parts={breakdown} />)}
        {breakdown?.member_scores && people.length > 1 && (
          <p className={styles.muted}>In order: {people.map(({ name }) => name).join(", then ")}.</p>
        )}
      </section>
      <section className={styles.section}>
        <h3>Other instructors</h3>
        {!outdated && <ReadStatus of={others} subject="other instructors" />}
        {others.data && (
          <>
            <Table label="Other instructors" columns={["Instructor", "Compatibility", "Available"]}>
              {others.data.alternatives.map((item) => (
                <tr key={item.instructor_id}>
                  <td>{item.instructor_name || "Unnamed"} <code>{item.instructor_id}</code></td>
                  <td>{score(item.score)}</td>
                  <td>{item.eligible ? "Yes" : `No. ${item.blocked_by.join(", ")}`}</td>
                </tr>
              ))}
            </Table>
            <p className={styles.muted}>
              Compared with current rules, where the assigned instructor scores {score(others.data.current.score)}. Nothing here changes an assignment.
            </p>
          </>
        )}
      </section>
    </Panel>
  );
}

export function ExplanationsView() {
  const [open, setOpen] = useState<{ run: string; index: number }>();
  const [search, setSearch] = useState("");
  const [review, setReview] = useState(false);
  const [type, setType] = useState("any");
  const [lesson, setLesson] = useState("any");
  const list = useSnapshot(EXPLANATIONS, "decisions", (signal) => api.decisions({}, signal));
  const { goTo } = useNavigation();
  const { data } = list;
  const all = data?.matches ?? [];
  const shown = all.map((match, index) => ({ match, index })).filter(({ match }) => (!review || needsReview(match))
    && (type === "any" || match.match_type === type)
    && (lesson === "any" || (match.type === "pair") === (lesson === "pair"))
    && matches(search, names(match), match.instructor_name, String(match.instructor_id), ...members(match).map(({ id }) => id)));
  // Row numbers belong to one run, so a refreshed list closes a record from an earlier one.
  const at = open && data?.run === open.run ? shown.findIndex(({ index }) => index === open.index) : -1;
  const match = open && data?.run === open.run ? all[open.index] : undefined;
  const step = (by: number) => {
    const next = at < 0 ? undefined : shown[at + by];
    return next && data ? () => setOpen({ run: data.run, index: next.index }) : undefined;
  };

  return (
    <Page fill title="Explanations" summary={data && all.length > 0 && <Summary items={facts(data.summary)} />}>
      <Split
        panel={open && match && (
          <Decision
            key={`${open.run} ${open.index}`}
            {...open}
            match={match}
            onClose={() => setOpen(undefined)}
            onReload={() => {
              setOpen(undefined);
              void list.reload();
            }}
            onMove={{ previous: step(-1), next: step(1) }}
          />
        )}
      >
        <ReadStatus of={list} subject="explanations" />
        {data && !all.length && !data.unassigned.length && (
          <EmptyState title="No single-slot result yet" action={<Button onClick={() => goTo("results")}>Open prior results</Button>}>
            <p>Match one slot to see why each instructor was chosen. Weekly results show their reasons in Review.</p>
          </EmptyState>
        )}
        {data && all.length > 0 && (
          <>
            <div className={styles.toolbar}>
              <Search label="Search explanations" value={search} onChange={setSearch} />
              <label>
                Matched by
                <select value={type} onChange={(event) => setType(event.target.value)}>
                  <option value="any">Any</option>
                  {["pre-assigned", "continuity", "compatibility"].map((id) => <option key={id} value={id}>{origin(id)}</option>)}
                </select>
              </label>
              <label>
                Lesson
                <select value={lesson} onChange={(event) => setLesson(event.target.value)}>
                  <option value="any">Any</option>
                  <option value="individual">Private</option>
                  <option value="pair">Semi-private</option>
                </select>
              </label>
              <label>
                <input type="checkbox" checked={review} onChange={(event) => setReview(event.target.checked)} />
                To check only ({all.filter(needsReview).length})
              </label>
            </div>
            <RecordList
              label="Explained bookings"
              what="booking"
              rows={shown.map(({ match: item, index }) => ({
                key: String(index), title: names(item), id: members(item).map(({ id }) => id).join(", "),
                detail: `${item.instructor_name || item.instructor_id}. ${origin(item.match_type)}. ${score(item.compatibility_score)}`,
                flag: item.review_label && item.review_label !== "Good match" ? item.review_label : item.continuity_dispute && "Continuity disputed",
              }))}
              openKey={match && String(open?.index)}
              onOpen={(key) => setOpen({ run: data.run, index: Number(key) })}
              empty="No bookings match."
            />
          </>
        )}
        {data && data.unassigned.length > 0 && (
          <section className={styles.section}>
            <h2>{count(data.unassigned.length, "unassigned swimmer")}</h2>
            <Table label="Unassigned swimmers" columns={["Swimmer", "Reason"]}>
              {data.unassigned.map((item) => (
                <tr key={`${item.class_id} ${item.swimmer_id}`}>
                  <td>{item.swimmer_name} <code>{item.swimmer_id}</code></td><td>{item.reason ?? "Not recorded"}</td>
                </tr>
              ))}
            </Table>
          </section>
        )}
      </Split>
    </Page>
  );
}
