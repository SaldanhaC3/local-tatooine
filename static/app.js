// Tiny helpers used across all pages
document.addEventListener('DOMContentLoaded', () => {
  // Auto-dismiss alerts after 5 s
  document.querySelectorAll('.alert').forEach(el => {
    setTimeout(() => el.remove(), 5000);
  });

  // Smooth scroll to #run anchor on client page
  if (location.hash === '#run') {
    const section = document.getElementById('run-section');
    if (section) {
      section.classList.remove('hidden');
      section.scrollIntoView({ behavior: 'smooth' });
    }
  }
});
