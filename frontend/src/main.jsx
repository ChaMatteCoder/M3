import React from 'react'
import { createRoot } from 'react-dom/client'
import 'leaflet/dist/leaflet.css'
import './styles.css'
import App from './App.jsx'
import { connect } from './connection.js'

connect()
createRoot(document.getElementById('root')).render(<App />)
