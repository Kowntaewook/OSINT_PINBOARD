import React from 'react';
import { createRoot } from 'react-dom/client';
import CommandCenter from './CommandCenter.jsx';
import './command.css';

createRoot(document.getElementById('root')).render(<React.StrictMode><CommandCenter /></React.StrictMode>);
