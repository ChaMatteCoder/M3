import React from 'react'
import { createRoot } from 'react-dom/client'
import 'leaflet/dist/leaflet.css'
import './styles.css'
import App from './App.jsx'
import { connect } from './connection.js'
import { applyPresentation, savedPresentation } from './apresentacao.js'

applyPresentation(savedPresentation())   // antes do primeiro desenho, sem piscar o tema
connect()
createRoot(document.getElementById('root')).render(<App />)
