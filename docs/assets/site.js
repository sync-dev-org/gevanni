// Optional helpers. Every page reads fully without this script.
(function () {
  "use strict";

  // On narrow screens, start with the guide contents folded.
  var contents = document.querySelector(".roll details");
  if (contents && window.matchMedia("(max-width: 980px)").matches) {
    contents.open = false;
  }

  // Add a copy button to each code block.
  if (!navigator.clipboard) {
    return;
  }
  document.querySelectorAll("pre:not(.no-copy) > code").forEach(function (code) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "copy-button";
    button.textContent = "Copy";
    button.setAttribute("aria-label", "Copy this code");
    button.addEventListener("click", function () {
      navigator.clipboard.writeText(code.innerText).then(function () {
        button.textContent = "Copied";
        window.setTimeout(function () { button.textContent = "Copy"; }, 1600);
      }, function () {
        button.textContent = "Copy failed";
      });
    });
    code.parentElement.appendChild(button);
  });
})();
