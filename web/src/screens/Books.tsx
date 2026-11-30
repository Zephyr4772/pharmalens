import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, post, type Row } from "../lib/api";
import { Empty, ErrorBox, Loading, Panel } from "../components/ui";
import { useMe } from "../state/me";

// The monthly Excel books (owner only): the sector book and one per tracked group, built on the 1st for the month just ended.
const pretty = (name: string) => name === "sector.xlsx" ? "Sector book (India)" : name.replace(/^group-/, "").replace(/\.xlsx$/, "").replace(/-/g, " ");
const kb = (b: number) => `${Math.max(1, Math.round(b / 1024))} KB`;

export default function Books() {
  const { owner, loaded } = useMe();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["books"], queryFn: () => get<{ data: Row[] }>("/books"), enabled: owner });
  const build = useMutation({ mutationFn: () => post("/admin/connectors/books_monthly/run", {}), onSettled: () => qc.invalidateQueries({ queryKey: ["books"] }) });
  if (!loaded) return <Loading />;
  if (!owner) return <Empty>The Excel books are available to the owner only.</Empty>;
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox e={q.error} />;
  const months = q.data?.data ?? [];
  return (
    <div className="stack">
      <Panel title="Monthly Excel books" sub="built on the 1st for the month just ended: summary, five years by area with charts, the month's timeline, definitions"
        right={<button disabled={build.isPending} onClick={() => build.mutate()}>{build.isPending ? "BUILDING… (a few minutes)" : "BUILD LAST MONTH NOW"}</button>}>
        {build.data && <div className="faint">{String((build.data as Row).message ?? "")}</div>}
        {!months.length ? <Empty>No books yet. The first set is built on the 1st, or use the button.</Empty> : months.map((m: Row) => (
          <div key={m.month} style={{ marginBottom: 14 }}>
            <div className="amb" style={{ marginBottom: 4 }}>{m.month} · {m.files.length} books</div>
            <div className="book-grid">{m.files.map((f: Row) => (
              <a key={f.name} href={`/api/v1/books/${m.month}/${f.name}`} className={f.name === "sector.xlsx" ? "book sector" : "book"}>
                <span>{pretty(f.name)}</span><span className="faint">{kb(f.bytes)}</span></a>
            ))}</div>
          </div>
        ))}
      </Panel>
    </div>
  );
}
