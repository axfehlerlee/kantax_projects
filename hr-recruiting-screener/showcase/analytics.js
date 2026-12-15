// Initialize Vercel Web Analytics - inline initialization
// Based on @vercel/analytics package for vanilla JS projects
(function() {
  'use strict';
  
  // Initialize analytics queue
  if (!window.va) {
    window.va = function a(...params) {
      if (!window.vaq) window.vaq = [];
      window.vaq.push(params);
    };
  }
  
  // Detect environment
  window.vam = 'production';
  
  // Inject the analytics script
  const src = 'https://va.vercel-scripts.com/v1/script.debug.js';
  
  if (document.head.querySelector(`script[src*="${src}"]`)) return;
  
  const script = document.createElement('script');
  script.src = src;
  script.defer = true;
  script.onerror = () => {
    console.log('[Vercel Web Analytics] Failed to load script. Please enable Web Analytics in your Vercel project.');
  };
  
  document.head.appendChild(script);
})();
