const revealNodes=[...document.querySelectorAll('.reveal')];
if('IntersectionObserver'in window&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
  const revealObserver=new IntersectionObserver(entries=>entries.forEach(entry=>{
    if(entry.isIntersecting){entry.target.classList.add('is-visible');revealObserver.unobserve(entry.target)}
  }),{threshold:.18});
  revealNodes.forEach(node=>revealObserver.observe(node));
}else revealNodes.forEach(node=>node.classList.add('is-visible'));
