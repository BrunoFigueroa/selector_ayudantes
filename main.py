"""Selector de ayudantes: línea de comandos.

Lee las postulaciones y la programación académica (ambas obligatorias: los datos
no viven en el repositorio), los parámetros de parametros.json, y escribe la
asignación propuesta en salidas/asignacion.xlsx. La interfaz web (app.py) usa el
mismo flujo (ayudantias/pipeline.py).

Uso:
  python main.py --datos POSTULACIONES.xlsx --oferta PROGRAMACION.xls
  python main.py --datos ... --oferta ... --cupos oferta       # toda la oferta CIT demanda ayudante
  python main.py --datos ... --oferta ... --parametros otro.json
  python main.py --datos ... --oferta ... --exportar-elegibilidad   # plantilla datos/elegibilidad.csv
"""
import argparse
from pathlib import Path

from ayudantias import costos, datos, pipeline
from ayudantias.config import Parametros

BASE = Path(__file__).parent


def parsear():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parametros", default=BASE / "parametros.json")
    ap.add_argument("--datos", required=True, help="postulaciones (.xls / .xlsx)")
    ap.add_argument("--oferta", required=True, help="programación académica SAP (.xls / .xlsx)")
    ap.add_argument("--cupos", choices=["historico", "todas", "oferta"], help="sobrescribe el JSON")
    ap.add_argument("--salida", default=BASE / "salidas" / "asignacion.xlsx")
    ap.add_argument("--exportar-elegibilidad", nargs="?", const=BASE / "datos" / "elegibilidad.csv",
                    metavar="CSV", help="escribe la plantilla de elegibilidad por alumno y termina")
    return ap.parse_args()


def main():
    args = parsear()
    p = Parametros.desde_json(args.parametros)
    if args.cupos:
        p = p.con(cupos=args.cupos)

    post, oferta = pipeline.cargar(args.datos, args.oferta)
    for c in post.attrs.get("opcionales_faltantes", []):
        print(f"AVISO: las postulaciones no traen la columna «{c}»: {datos.EFECTO_OPCIONAL[c]}.")
    if args.exportar_elegibilidad:
        ruta = Path(args.exportar_elegibilidad)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        pipeline.plantilla_elegibilidad(costos.anotar(post, p)).to_csv(ruta, index=False)
        print(f"Plantilla de elegibilidad escrita en {ruta}.\n"
              f"Complete la columna elegible_manual (SI / NO / vacío) y apúntela en "
              f"parametros.json -> elegibilidad.archivo_elegibilidad.")
        return

    r = pipeline.ejecutar(post, oferta, p)
    info = r.info

    print(f"Postulaciones: {len(r.post)} | alumnos: {r.post['alumno'].nunique()} | "
          f"secciones: {len(r.secciones)} | con cupo: {int((r.secciones['cupos'] > 0).sum())}")
    print(f"Pesos a/b/c/d = {p.a}/{p.b}/{p.c}/{p.d} | modo no elegibles: {p.modo_no_elegibles} | "
          f"elegibles: promedio >= {p.promedio_minimo}, nota >= {p.nota_minima_ramo} "
          f"({int(r.post['elegible'].sum())} de {len(r.post)} postulaciones)")
    print(f"Gravedad no elegibles: g = {p.peso_gravedad}, subpesos nota/promedio = "
          f"{p.subpeso_nota:.2f}/{p.subpeso_promedio:.2f} | causal: ventana {p.ventana_causal} semestres "
          f"(actual {r.post.attrs.get('semestre_actual')}), modo {p.modo_causal}, "
          f"{r.post.loc[r.post['causal_reciente'], 'alumno'].nunique()} alumnos afectados")
    print(f"Oferta: {oferta['sigla'].nunique()} cursos, {len(oferta)} unidades | "
          f"secciones con bloque: {len(r.horarios)}")
    pasadas = f" (1ª pasada {info['flujo_pasada_1']}, 2ª pasada {info['flujo_pasada_2']})" \
        if "flujo_pasada_2" in info else ""
    print(f"Red: {info['nodos']} nodos, {info['aristas']} aristas | flujo={info['flujo']}{pasadas} | "
          f"algoritmo {info['segundos'] * 1000:.0f} ms | cálculo completo {info['segundos_calculo'] * 1000:.0f} ms\n")
    print(r.comparacion.to_string())

    if len(r.sin_cubrir):
        print(f"\nCupos sin cubrir: {len(r.sin_cubrir)} -> hoja 'Decisión manual' "
              f"({int((r.manual['motivo'] == 'no elegible').sum())} candidatos no elegibles)")

    Path(args.salida).parent.mkdir(parents=True, exist_ok=True)
    pipeline.a_excel(r, args.salida)
    print(f"\nResultado escrito en {args.salida}")


if __name__ == "__main__":
    main()
