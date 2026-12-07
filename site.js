(function(){
  var root=document.documentElement;
  function current(){var t=root.getAttribute("data-theme");if(t)return t;return window.matchMedia&&window.matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}
  var tb=document.getElementById("theme-toggle");
  if(tb)tb.addEventListener("click",function(){var n=current()==="dark"?"light":"dark";root.setAttribute("data-theme",n);try{localStorage.setItem("qd-theme",n)}catch(e){}});
  document.querySelectorAll("pre.cmd").forEach(function(pre){
    var b=document.createElement("button");b.type="button";b.className="copy";b.textContent="Copy";b.setAttribute("aria-label","Copy command");
    b.addEventListener("click",function(){
      var text=pre.querySelector("code").innerText;
      function done(){b.textContent="Copied";setTimeout(function(){b.textContent="Copy"},1500)}
      if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(text).then(done,fallback)}else fallback();
      function fallback(){var ta=document.createElement("textarea");ta.value=text;ta.style.position="fixed";ta.style.opacity="0";document.body.appendChild(ta);ta.select();try{document.execCommand("copy");done()}catch(e){b.textContent="Press Ctrl+C"}document.body.removeChild(ta)}
    });
    pre.appendChild(b);
  });
})();
