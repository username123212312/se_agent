import React, { useState, useEffect } from 'react'
import Chat from './components/Chat'
import FormUI from './components/Form'
import './styles.css'

export default function App(){
  const [mode, setMode] = useState('chat')
  const [token, setToken] = useState('')
  const [model, setModel] = useState(null)
  const [models, setModels] = useState([])
  const fetchModels = async () => {
    if(!token) return setModels([])
    try{
      const r = await fetch(`/api/models?token=${encodeURIComponent(token)}`)
      const d = await r.json()
      if(d.models && d.models.length){
        setModels(d.models)
        setModel(current => current || d.models[0])
      } else {
        setModels([])
      }
    }catch(e){
      setModels([])
    }
  }

  return (
    <div className="app">
      <div className="topbar">
        <div style={{display:'flex',gap:8}}>
          <button className="btn" onClick={()=>setMode('chat')} style={{background: mode==='chat' ? undefined : '#e6eefc', color: mode==='chat'? '#fff':'#0f62fe'}}>Chat UI</button>
          <button className="btn" onClick={()=>setMode('form')} style={{background: mode==='form' ? undefined : '#e6eefc', color: mode==='form'? '#fff':'#0f62fe'}}>Form UI</button>
        </div>

        <div style={{marginLeft:'auto', display:'flex', gap:8, alignItems:'center'}}>
          <input placeholder="HuggingFace token" value={token} onChange={e=>setToken(e.target.value)} style={{padding:8,width:260}} />
          <button className="btn" onClick={fetchModels} style={{marginLeft:8}}>Load Models</button>
          <select value={model||''} onChange={e=>setModel(e.target.value)} style={{marginLeft:8,padding:8}}>
            <option value="">Select model</option>
            {models.map(m=> <option key={m} value={m}>{m}</option>)}
          </select>
        </div>
      </div>

      <div style={{display:'flex', gap:20, marginTop:16}}>
        <div style={{flex:1}}>
          {mode==='chat' ? (
            <Chat token={token} model={model} />
          ) : (
            <FormUI token={token} model={model} />
          )}
        </div>
        <div className="sidebar">
          <div className="section">
            <div className="label">Quick Tips</div>
            <div className="muted">Use the Form UI to enter counts directly, or chat with the assistant to analyze requirements.</div>
          </div>
        </div>
      </div>
    </div>
  )
}
