import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.jsx';
import { captureReturn } from './supabase.js';
import { installFeel } from './motion.js';
import { installErrorReports } from './errors.js';
// The fonts come with the app (no font website), so they work offline and the security rules stay strict.
import '@fontsource-variable/fraunces/opsz.css'; // headings
import '@fontsource-variable/fraunces/wght-italic.css';
import '@fontsource-variable/plus-jakarta-sans/wght.css'; // everything else
import '@fontsource-variable/plus-jakarta-sans/wght-italic.css';
import './styles.css';

installErrorReports(); // errors in the screens are reported, so whoever runs Ballava hears about them (src/errors.js)
captureReturn(); // coming back from Google or from a link in an email: take the details out of the address bar first
installFeel(); // taps ripple, phones buzz lightly, dishes catch the light under the mouse (src/motion.js)
createRoot(document.getElementById('root')).render(<App />);

// Offline support + "Add to Home screen" (only on a real website or localhost).
try {
  if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost') && !navigator.webdriver) {
    window.addEventListener('load', () => { try { navigator.serviceWorker.register('sw.js').catch(() => {}); } catch { /* not allowed here */ } });
  }
} catch { /* some embedded viewers block service workers */ }
