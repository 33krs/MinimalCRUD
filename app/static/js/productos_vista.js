// Alterna entre vista de tarjetas y vista de tabla en /productos.
// Puramente de presentación (ambas vistas ya vienen renderizadas por el
// servidor); solo decide cuál mostrar y recuerda la preferencia del
// visitante en este navegador.
document.addEventListener("DOMContentLoaded", function () {
    const grid = document.getElementById("vista-grid");
    const tabla = document.getElementById("vista-tabla");
    const btnGrid = document.getElementById("btn-vista-grid");
    const btnTabla = document.getElementById("btn-vista-tabla");

    function aplicarVista(vista) {
        const esTabla = vista === "tabla";
        grid.hidden = esTabla;
        tabla.hidden = !esTabla;
        btnGrid.classList.toggle("btn-secondary", !esTabla);
        btnGrid.classList.toggle("btn-outline-secondary", esTabla);
        btnTabla.classList.toggle("btn-secondary", esTabla);
        btnTabla.classList.toggle("btn-outline-secondary", !esTabla);
    }

    function guardarVista(vista) {
        try {
            localStorage.setItem("minimal_productos_vista", vista);
        } catch (e) {
            // localStorage puede fallar (modo privado, etc.) — no es crítico.
        }
    }

    let vistaGuardada = "grid";
    try {
        vistaGuardada = localStorage.getItem("minimal_productos_vista") || "grid";
    } catch (e) {
        // usa el valor por defecto
    }

    aplicarVista(vistaGuardada);

    btnGrid.addEventListener("click", function () {
        aplicarVista("grid");
        guardarVista("grid");
    });
    btnTabla.addEventListener("click", function () {
        aplicarVista("tabla");
        guardarVista("tabla");
    });
});
