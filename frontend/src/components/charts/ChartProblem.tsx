/** The same numbers are always under a chart as a table, so nothing is missing without it. */
export default function ChartProblem() {
  return (
    <p role="alert" className="text-sm text-slate-300">
      The chart couldn’t be drawn. The same numbers are in the table below.
    </p>
  )
}
