import React, { useState, useRef, useEffect } from 'react'

export default function Chat({ token, model }){
  const [messages, setMessages] = useState([])
  const [text, setText] = useState('')
  const [sessionId, setSessionId] = useState(() => localStorage.getItem('se-estimator-session-id') || '')
  const [localToken, setLocalToken] = useState(token || '')

  // Keep local token in sync with prop changes
  useEffect(()=>{
    setLocalToken(token || '')
  }, [token])
  const scrollRef = useRef()

  useEffect(()=>{ if(scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight }, [messages])

  useEffect(()=>{
    const bootstrap = async ()=>{
      try{
        if(!localToken){
          setMessages([{ role:'assistant', text: 'Please provide a Hugging Face token in the top-right input before starting the interview.' }])
          return
        }

        const res = await fetch('/api/chat', {
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify({ message:'', model, token: localToken, session_id: sessionId || null })
        })
        const j = await res.json()
        if(j.session_id){
          setSessionId(j.session_id)
          localStorage.setItem('se-estimator-session-id', j.session_id)
        }
        const initialText = [j.reply, j.question].filter(Boolean).join('\n\n')
        setMessages([{ role:'assistant', text: initialText || 'I am ready to collect your estimation inputs.' }])
      }catch(e){
        setMessages([{ role:'assistant', text: 'I could not start the interview.' }])
      }
    }

    // Boot when a token becomes available
    bootstrap()
  }, [localToken])

  const send = async ()=>{
    if(!text) return
    const userMsg = { role:'user', text }
    setMessages(m=>[...m, userMsg])
    setText('')
    try{
      if(!localToken){
        setMessages(m=>[...m, {role:'assistant', text: 'Please provide a Hugging Face token before continuing.'}])
        return
      }

      const res = await fetch('/api/chat', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({message:text, model, token: localToken, session_id: sessionId || null})})
      const j = await res.json()
      if(j.session_id){
        setSessionId(j.session_id)
        localStorage.setItem('se-estimator-session-id', j.session_id)
      }
      const responseText = [j.reply, j.question].filter(Boolean).join('\n\n')
      setMessages(m=>[...m, {role:'assistant', text: responseText || 'Error from assistant'}])
    }catch(e){
      setMessages(m=>[...m, {role:'assistant', text: 'Failed to contact backend.'}])
    }
  }

  const askQuick = (q)=>{ setText(q); setTimeout(()=>document.getElementById('chat-input')?.focus(),50) }

  return (
    <div>
      <div ref={scrollRef} className="chat-window">
        {messages.map((m,i)=> (
          <div key={i} className={`message ${m.role==='user' ? 'user' : 'assistant'}`}>
            <div className={`bubble ${m.role==='assistant' ? 'assistant' : ''}`}>
              <div style={{fontSize:13, marginBottom:6, opacity:0.9}}><strong>{m.role==='user' ? 'You' : 'Assistant'}</strong></div>
              <div style={{whiteSpace:'pre-wrap'}}>{m.text}</div>
            </div>
          </div>
        ))}
      </div>

      <div style={{display:'flex', gap:8, marginTop:12}}>
        <input id="chat-input" style={{flex:1,padding:12,borderRadius:8,border:'1px solid #e6eefc'}} value={text} onChange={e=>setText(e.target.value)} placeholder="Describe the project or ask for next question" disabled={!localToken} />
        <button className="btn" onClick={send} disabled={!localToken || !text}>Send</button>
      </div>

      <div style={{marginTop:12, display:'flex', gap:8}}>
        <button className="btn" onClick={()=>askQuick('How many external inputs (EI) does the system have?')}>Ask EI</button>
        <button className="btn" onClick={()=>askQuick('List external outputs (EO) expected')}>Ask EO</button>
        <button className="btn" onClick={()=>askQuick('List major actors and their types (simple/average/complex)')}>Ask Actors</button>
      </div>
    </div>
  )
}
