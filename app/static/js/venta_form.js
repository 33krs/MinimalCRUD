// Filas dinámicas del formulario de venta + cálculo de subtotal/total en
// vivo (solo UX: la validación real de stock ocurre en el servidor dentro
// de la transacción). Sin frameworks, DOM plano.
document.addEventListener("DOMContentLoaded", function () {
    const body = document.getElementById("items-body");
    const totalEl = document.getElementById("total-venta");
    const plantillaSelect = document.querySelector(".producto-select");

    function formatoMoneda(valor) {
        return "$" + Math.round(valor).toLocaleString("es-CL");
    }

    function recalcularFila(tr) {
        const select = tr.querySelector(".producto-select");
        const cantidadInput = tr.querySelector(".cantidad-input");
        const opcion = select.options[select.selectedIndex];
        const precio = opcion ? parseFloat(opcion.dataset.precio || "0") : 0;
        const cantidad = parseInt(cantidadInput.value || "0", 10);
        const subtotal = precio * (isNaN(cantidad) ? 0 : cantidad);
        tr.querySelector(".subtotal-celda").textContent = formatoMoneda(subtotal);
        return subtotal;
    }

    function recalcularTotal() {
        let total = 0;
        body.querySelectorAll("tr").forEach(function (tr) {
            total += recalcularFila(tr);
        });
        totalEl.textContent = formatoMoneda(total);
    }

    function nuevaFila() {
        const tr = document.createElement("tr");

        const tdSelect = document.createElement("td");
        tdSelect.appendChild(plantillaSelect.cloneNode(true));

        const tdCantidad = document.createElement("td");
        tdCantidad.innerHTML =
            '<input class="form-control cantidad-input" type="number" name="cantidad[]" min="1" value="1" required>';

        const tdSubtotal = document.createElement("td");
        tdSubtotal.className = "subtotal-celda text-end";
        tdSubtotal.textContent = "$0";

        const tdBoton = document.createElement("td");
        tdBoton.innerHTML = '<button type="button" class="btn btn-sm btn-outline-danger btn-quitar-item">Quitar</button>';

        tr.append(tdSelect, tdCantidad, tdSubtotal, tdBoton);
        return tr;
    }

    document.getElementById("btn-agregar-item").addEventListener("click", function () {
        body.appendChild(nuevaFila());
    });

    body.addEventListener("click", function (event) {
        if (event.target.classList.contains("btn-quitar-item") && body.rows.length > 1) {
            event.target.closest("tr").remove();
            recalcularTotal();
        }
    });

    body.addEventListener("input", recalcularTotal);
    body.addEventListener("change", recalcularTotal);

    recalcularTotal();
});
