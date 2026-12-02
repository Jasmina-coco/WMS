// "Chop etish" tugmalari. Inline onclick ishlatilmaydi — Content-Security-Policy
// faqat fayldan yuklangan skriptlarga ruxsat beradi.
document.addEventListener("click", (event) => {
  if (event.target.closest("[data-print]")) {
    window.print();
  }
});
