// Tailwind looks through these files for class names and keeps only the ones it finds.
// Class names must be written out in full in the code (for example 'bg-emerald-50'), never pieced together.
module.exports = {
  content: ['./index.html', './pages/**/*.html', './assets/js/**/*.js'],
  theme: { extend: {} },
  plugins: [],
};
