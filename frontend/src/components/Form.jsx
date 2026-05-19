import React, { useState } from 'react'

export default function FormUI({ token, model }){
  const [name, setName] = useState('My Project')
  const [description, setDescription] = useState('')

  const emptyCounts = { low:0, avg:0, high:0 }
  const [ei, setEi] = useState({...emptyCounts})
  const [eo, setEo] = useState({...emptyCounts})
  const [eq, setEq] = useState({...emptyCounts})
  const [ilf, setIlf] = useState({...emptyCounts})
  const [eif, setEif] = useState({...emptyCounts})
  const [gsc, setGsc] = useState(Array(14).fill(0))

  const [actors, setActors] = useState({simple:0, average:0, complex:0})
  const [useCases, setUseCases] = useState({simple:0, average:0, complex:0})
  const [techFactors, setTechFactors] = useState(Array(13).fill(0))
  const [envFactors, setEnvFactors] = useState(Array(8).fill(0))

  const [result, setResult] = useState(null)

  const quickAnalyze = async ()=>{
    const res = await fetch('/api/quick_analyze', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({description, model, token})})
    const j = await res.json()
    alert(j.reply || 'No reply')
  }

  const submitEstimate = async ()=>{
    const payload = {
      project: { name, description, hourly_rate:50, fp_productivity:8, ucp_productivity:20 },
      fp_input: { ei, eo, eq, ilf, eif, gsc },
      ucp_input: { actors, use_cases: useCases, technical_factors: techFactors, environmental_factors: envFactors }
    }
    const res = await fetch('/api/estimate', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)})
    const j = await res.json()
    setResult(j)
  }

  const downloadPdf = async ()=>{
    const payload = {
      project: { name, description, hourly_rate:50, fp_productivity:8, ucp_productivity:20 },
      fp_input: { ei, eo, eq, ilf, eif, gsc },
      ucp_input: { actors, use_cases: useCases, technical_factors: techFactors, environmental_factors: envFactors }
    }
    const res = await fetch('/api/report', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)})
    if(res.ok){
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${name.replace(/\s+/g,'_')}_estimation.pdf`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
    }else{
      alert('Failed to generate PDF')
    }
  }

  return (
    <div>
      <div className="section">
        <label className="label">Project</label>
        <input style={{display:'block',width:'100%',padding:8}} value={name} onChange={e=>setName(e.target.value)} />
        <textarea style={{display:'block',width:'100%',padding:8,marginTop:8}} value={description} onChange={e=>setDescription(e.target.value)} />
      </div>

      <div className="section">
        <div className="label">Function Point Inputs</div>
        <div className="form-grid">
          <div>
            <div className="label">External Inputs (EI)</div>
            <input type="number" value={ei.low} onChange={e=>setEi({...ei, low: Number(e.target.value)})} /> Low
            <input type="number" value={ei.avg} onChange={e=>setEi({...ei, avg: Number(e.target.value)})} /> Avg
            <input type="number" value={ei.high} onChange={e=>setEi({...ei, high: Number(e.target.value)})} /> High
          </div>
          <div>
            <div className="label">External Outputs (EO)</div>
            <input type="number" value={eo.low} onChange={e=>setEo({...eo, low: Number(e.target.value)})} /> Low
            <input type="number" value={eo.avg} onChange={e=>setEo({...eo, avg: Number(e.target.value)})} /> Avg
            <input type="number" value={eo.high} onChange={e=>setEo({...eo, high: Number(e.target.value)})} /> High
          </div>
        </div>
      </div>

      <div style={{display:'flex',gap:8}}>
        <button className="btn" onClick={quickAnalyze}>Quick analyze</button>
        <button className="btn" onClick={submitEstimate}>Calculate</button>
        <button className="btn" onClick={downloadPdf}>Generate PDF</button>
      </div>

      {result && (
        <div style={{marginTop:12,border:'1px solid #eef3f8',padding:12}}>
          <div className="label">Results</div>
          <pre style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(result, null, 2)}</pre>
        </div>
      )}
    </div>
  )
}
