// Optional helpers. Every page reads fully without this script.
(function () {
  "use strict";

  // On narrow screens, start with the guide's table of contents folded.
  var toc = document.querySelector(".toc details");
  if (toc && window.matchMedia("(max-width: 980px)").matches) {
    toc.open = false;
  }

  // Label each table cell with its column heading, for the stacked layout on narrow screens.
  document.querySelectorAll(".table-wrap table").forEach(function (table) {
    var headings = Array.prototype.map.call(table.querySelectorAll("thead th"), function (th) {
      return th.textContent.trim();
    });
    if (!headings.length) {
      return;
    }
    table.querySelectorAll("tbody tr").forEach(function (row) {
      Array.prototype.forEach.call(row.children, function (cell, index) {
        if (headings[index]) {
          cell.setAttribute("data-label", headings[index]);
        }
      });
    });
    table.classList.add("labeled");
  });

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
      var text = code.innerText;
      navigator.clipboard.writeText(text).then(function () {
        button.textContent = "Copied";
        button.dataset.state = "done";
        window.setTimeout(function () {
          button.textContent = "Copy";
          delete button.dataset.state;
        }, 1600);
      }, function () {
        button.textContent = "Copy failed";
      });
    });
    code.parentElement.appendChild(button);
  });
})();
