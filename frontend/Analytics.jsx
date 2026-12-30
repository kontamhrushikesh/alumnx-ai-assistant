import React, { useState } from 'react'
import {
  ArrowLeft, ArrowUpRight, Bot, CalendarDays, Check, ChevronDown,
  CircleDollarSign, Layers, MessageCircle, MessagesSquare, Search, Smile, User, X,
} from 'lucide-react'
import './analytics.css'

const humanLabels = { happy: 'Happy', neutral: 'Neutral', unhappy: 'Not happy' }
const aiLabels = { positive: 'Positive', neutral: 'Neutral', negative: 'Negative' }
const palette = ['#07876a', '#6797dc', '#dda249', '#9073c6', '#d78073', '#4faaba']
const integer = new Intl.NumberFormat('en-US')
const number = n => n == null ? 'Unknown' : integer.format(n)
const percent = (n, total) => total ? Math.round(n / total * 100) + '%' : '—'
const money = n => {
  if (n == null) return 'Unknown'
  if (n > 0 && n < 0.000001) return '<$0.000001'
  return '$' + n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 6 })
}
const displayDate = new Intl.DateTimeFormat('en', {
  month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit',
})
const date = when => Number.isFinite(when) ? displayDate.format(when) : 'Date unknown'

// A late vote replaces the estimate in all counts for this reply.
function rating(reply) {
  if (Object.hasOwn(humanLabels, reply.feedback)) {
    return { source: 'Human provided', value: reply.feedback, label: humanLabels[reply.feedback] }
  }
  if (Object.hasOwn(aiLabels, reply.sentiment)) {
    return { source: 'AI evaluated', value: reply.sentiment, label: aiLabels[reply.sentiment] }
  }
  return null
}

function usage(replies) {
  // An empty list records a local operation. Missing telemetry cannot establish a zero.
  const stages = replies.flatMap(r => r.stages ?? [{}])
  function sum(key) {
    return stages.every(s => Number.isFinite(s[key]))
      ? stages.reduce((total, s) => total + s[key], 0) : null
  }
  const input = sum('input')
  const output = sum('output')
  const total = input == null || output == null ? null : input + output
  return { input, output, total, cost: sum('cost') }
}

function conversations(threads, since) {
  const rows = []
  for (const thread of threads) {
    let question = ''
    const replies = []
    for (const message of thread.messages) {
      if (message.role === 'user') question = message.text
      if (message.role !== 'assistant') continue
      const time = Date.parse(message.createdAt || thread.updatedAt)
      if (since && !(time >= since)) continue
      replies.push({
        ...message, time, question, rating: rating(message),
        category: message.category?.trim() || 'Other',
      })
    }
    if (replies.length) {
      rows.push({
        id: thread.id, title: thread.title || 'Untitled chat', replies,
        time: replies.at(-1).time, ...usage(replies),
      })
    }
  }
  return rows.sort((a, b) => b.time - a.time)
}

function Metric({ icon: Icon, label, value, detail }) {
  return <div className="ia-metric">
    <div className="ia-metric-label"><Icon size={16} aria-hidden="true" />{label}</div>
    <strong>{value}</strong>
    <span>{detail}</span>
  </div>
}

function Topics({ replies }) {
  const counts = new Map()
  replies.forEach(r => counts.set(r.category, (counts.get(r.category) ?? 0) + 1))
  const topics = Array.from(counts).sort((a, b) => b[1] - a[1])
  let offset = 0
  return <section className="ia-panel">
    <h2>Question types</h2>
    <div className="ia-topics">
      <div className="ia-ring" aria-hidden="true">
        <svg viewBox="0 0 120 120" fill="none" strokeWidth="13">
          <circle cx="60" cy="60" r="51" stroke="#edf3f0" />
          {topics.map(([category, count], i) => {
            const arc = count / replies.length * 100
            const start = offset
            offset += arc
            return <circle key={category} cx="60" cy="60" r="51" pathLength="100"
              stroke={palette[i % palette.length]} strokeDasharray={`${arc} ${100 - arc}`}
              strokeDashoffset={-start} transform="rotate(-90 60 60)" />
          })}
        </svg>
        <div><strong>{number(replies.length)}</strong>{replies.length === 1 ? 'question' : 'questions'}</div>
      </div>
      {topics.length ? <ul>
        {topics.map(([name, count], index) => <li key={name}>
          <svg width="9" height="9" aria-hidden="true">
            <circle cx="4.5" cy="4.5" r="4.5" fill={palette[index % palette.length]} />
          </svg>
          <span>{name}</span>
          <strong>{number(count)}</strong>
          <span className="ia-percent">{percent(count, replies.length)}</span>
        </li>)}
      </ul> : <p>Topics appear here as you ask questions.</p>}
    </div>
  </section>
}

function Distribution({ human, items }) {
  const Icon = human ? User : Bot
  const labels = human ? humanLabels : aiLabels
  const groups = Object.entries(labels).map(([key, label]) => ({
    key, label, count: items.filter(r => r.rating.value === key).length,
  }))
  let offset = 0
  return <div className="ia-source">
    <div className="ia-source-heading">
      <Icon size={16} aria-hidden="true" />
      <strong>{human ? 'Human provided' : 'AI evaluated'}</strong>
      <span>{number(items.length)} {human
        ? (items.length === 1 ? 'rating' : 'ratings')
        : (items.length === 1 ? 'estimate' : 'estimates')}</span>
    </div>
    <svg width="100%" height="8" className="ia-track" aria-hidden="true">
      {items.length > 0 && groups.map(g => {
        const start = offset
        offset += g.count
        return <rect key={g.key} className={'ia-' + g.key} x={100 * start / items.length + '%'}
          width={100 * g.count / items.length + '%'} height="8" />
      })}
    </svg>
    <div className="ia-labels">
      {groups.map(g => <span key={g.key}>
        <i className={'ia-' + g.key} aria-hidden="true" />{g.label} <b>{number(g.count)}</b>
      </span>)}
    </div>
  </div>
}

function Query({ reply, first }) {
  const { input, output, cost } = usage([reply])
  const { rating: vote } = reply
  return <details className="ia-query" open={first || undefined}>
    <summary>
      <ChevronDown size={14} aria-hidden="true" />
      <strong>{reply.question || 'Request'}</strong>
      <span>{money(cost)}</span>
    </summary>
    <div className="ia-query-content">
      <div className="ia-query-meta">
        <span>{reply.category}</span>
        {vote ? <span><i className={'ia-' + vote.value} />{vote.source} · {vote.label}</span>
          : <span>Sentiment unknown</span>}
        <time>{date(reply.time)}</time>
      </div>
      <p>{reply.text}</p>
      <div className="ia-table-scroll">
        <table aria-label="Usage by processing stage">
          <thead><tr><th>Stage</th><th>Input tokens</th><th>Output tokens</th><th>Est. cost</th></tr></thead>
          <tbody>
            {reply.stages?.length ? reply.stages.map((s, i) => <tr key={i}>
              <td>{s.stage}{s.model && <small>{s.model}</small>}</td>
              <td>{number(s.input)}</td><td>{number(s.output)}</td><td>{money(s.cost)}</td>
            </tr>) : <tr><td colSpan="4">
              {reply.stages ? 'No model calls' : 'Usage data unavailable'}
            </td></tr>}
          </tbody>
          <tfoot><tr><th>Query total</th><td>{number(input)}</td><td>{number(output)}</td><td>{money(cost)}</td></tr></tfoot>
        </table>
      </div>
    </div>
  </details>
}

function Conversation({ row, onOpen }) {
  return <details className="ia-conversation">
    <summary className="ia-grid">
      <div className="ia-name">
        <span className="ia-chat-icon"><MessageCircle size={17} /></span>
        <div><strong>{row.title}</strong><time>{date(row.time)}</time></div>
      </div>
      <span className="ia-reply-count">{number(row.replies.length)}</span>
      <span className="ia-token-count">{number(row.total)}</span>
      <span>{money(row.cost)}</span>
      <ChevronDown size={17} aria-hidden="true" />
    </summary>
    <div className="ia-inspect">
      <div className="ia-inspect-head">
        <div>
          <strong>{number(row.replies.length)} {row.replies.length === 1 ? 'reply' : 'replies'}</strong>
          <span>{number(row.input)} input · {number(row.output)} output tokens</span>
        </div>
        <button type="button" onClick={() => onOpen(row.id)}>Open chat <ArrowUpRight size={15} /></button>
      </div>
      {[...row.replies].reverse().map((reply, i) =>
        <Query key={reply.id} reply={reply} first={i === 0} />)}
    </div>
  </details>
}

export default function Analytics({ threads, onOpen, onBack }) {
  const [days, setDays] = useState(0)
  const [search, setSearch] = useState('')
  const rows = conversations(threads, days ? Date.now() - days * 86400000 : 0)
  const replies = rows.flatMap(row => row.replies)
  const totals = usage(replies)
  const human = replies.filter(r => r.rating?.source === 'Human provided')
  const ai = replies.filter(r => r.rating?.source === 'AI evaluated')
  const pending = replies.length - human.length - ai.length
  const happy = human.filter(r => r.rating.value === 'happy').length
  const term = search.trim().toLowerCase()
  const matches = text => text?.toLowerCase().includes(term)
  const filtered = rows.filter(row => !term || matches(row.title)
    || row.replies.some(r => matches(r.question) || matches(r.text) || matches(r.category)))

  return <div className="insights" role="region" aria-label="Analytics">
    <div className="ia-wrap">
      <header className="ia-header">
        <button type="button" className="ia-back" onClick={onBack} aria-label="Back to chats" title="Back to chats">
          <ArrowLeft size={19} />
        </button>
        <h1>Analytics</h1>
        <div className="ia-filter">
          <CalendarDays size={16} />
          <select aria-label="Filter replies by time" value={days} onChange={e => setDays(+e.target.value)}>
            <option value="0">All time</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option>
          </select>
          <ChevronDown size={15} />
        </div>
      </header>
      <div className="ia-stats">
        <Metric icon={MessagesSquare} label="Replies" value={number(replies.length)}
          detail={`${number(rows.length)} ${rows.length === 1 ? 'conversation' : 'conversations'}`} />
        <Metric icon={Smile} label="Happy ratings" value={percent(happy, human.length)}
          detail={human.length ? `${number(happy)} of ${number(human.length)} human ratings` : 'No human ratings yet'} />
        <Metric icon={Layers} label="Total tokens" value={number(totals.total)}
          detail={`${number(totals.input)} in · ${number(totals.output)} out`} />
        <Metric icon={CircleDollarSign} label="Estimated cost" value={money(totals.cost)}
          detail={totals.cost == null ? 'Missing usage or rate' : 'Model usage in USD'} />
      </div>
      <div className="ia-charts">
        <Topics replies={replies} />
        <section className="ia-panel">
          <h2>Feedback &amp; sentiment</h2>
          <Distribution human items={human} />
          <Distribution items={ai} />
          <p className="ia-note"><Check size={14} />{pending
            ? `Ratings take priority. ${number(pending)} ${pending === 1 ? 'reply has' : 'replies have'} no sentiment data.`
            : 'Only unrated replies count toward AI estimates.'}</p>
        </section>
      </div>
      <section className="ia-panel ia-history">
        <div className="ia-history-head">
          <h2>Conversations</h2>
          <div className="ia-search">
            <Search size={16} aria-hidden="true" />
            <input type="search" aria-label="Search conversations" placeholder="Search conversations"
              value={search} onChange={e => setSearch(e.target.value)} />
            {search && <button type="button" aria-label="Clear search" onClick={() => setSearch('')}><X size={15} /></button>}
          </div>
        </div>
        {filtered.length ? <>
          <div className="ia-grid ia-cols" aria-hidden="true">
            <span>Conversation</span><span className="ia-reply-count">Replies</span>
            <span className="ia-token-count">Tokens</span><span>Est. cost</span>
          </div>
          {filtered.map(row => <Conversation key={row.id} row={row} onOpen={onOpen} />)}
        </> : <div className="ia-empty">
          <MessagesSquare size={26} />
          <h3>{term ? 'No matching conversations' : days ? 'No replies in this period' : 'Your first chat starts here'}</h3>
          <p>{term ? 'Try a different title, topic or message.' : days
            ? 'Change the time range to see earlier conversations.'
            : 'Ask a question to see replies, feedback and costs by conversation.'}</p>
          <button type="button" onClick={term ? () => setSearch('') : days ? () => setDays(0) : onBack}>
            {term ? 'Clear search' : days ? 'Show all time' : 'Go to chat'}
          </button>
        </div>}
      </section>
    </div>
  </div>
}
