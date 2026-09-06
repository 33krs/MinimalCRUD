// Añade/quita filas de ítems en el formulario de pedido. Sin frameworks,
// solo DOM plano: validación real sigue ocurriendo en el servidor.
document.addEventListener("DOMContentLoaded", function () {
    const body = document.getElementById("items-body");
    const plantillaFila = () => {
        const tr = document.createElement("tr");
        tr.innerHTML = `
            <td><input class="form-control" name="producto[]" maxlength="255"></td>
            <td><input class="form-control" type="number" name="cantidad[]" min="1" value="1"></td>
            <td><input class="form-control" type="number" step="0.01" min="0" name="precio_unitario[]"></td>
            <td><button type="button" class="btn btn-sm btn-outline-danger btn-quitar-item">Quitar</button></td>`;
        return tr;
    };

    document.getElementById("btn-agregar-item").addEventListener("click", function () {
        body.appendChild(plantillaFila());
    });

    body.addEventListener("click", function (event) {
        if (event.target.classList.contains("btn-quitar-item") && body.rows.length > 1) {
            event.target.closest("tr").remove();
        }
    });
});
