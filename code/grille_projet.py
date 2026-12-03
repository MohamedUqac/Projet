"""
grille_projet.py - Le quadrillage 64x64 du Lab 1 avec SON obstacle, pour le Projet.

Reutilise planif.vue (le meme module que l'application matplotlib du Lab 1) : la grille et
l'obstacle noir ne sont pas recopies. Y sont ajoutes la zone d'arret (obstacle + marge,
pointille rouge) et la tortue avec sa trace. Une position turtlesim se ramene a la grille
par  x_grille = x_turtlesim / echelle  avec  echelle = canvas_width / largeur_cellules.
"""

from __future__ import annotations

from typing import Any


class VueGrilleProjet:
    def __init__(self, monde: Any, affichage: dict[str, Any], canvas_width: float,
                 marge_turtlesim: float, trace_max_points: int = 2000):
        self.monde = monde
        self.affichage = affichage
        self.echelle = float(canvas_width) / monde.largeur_cellules
        self.marge_cellules = float(marge_turtlesim) / self.echelle
        self.trace_max_points = trace_max_points
        self.figure: Any = None
        self._point: Any = None
        self._ligne: Any = None
        self._plan_ligne: Any = None
        self._depart: Any = None
        self._but: Any = None
        self._xs: list[float] = []
        self._ys: list[float] = []
        self._a_ignorer = 5   # avant le 1er message turtlesim, la pose est celle par defaut

    def construire(self) -> None:
        import matplotlib.pyplot as plt  # noqa: PLC0415
        from matplotlib.patches import Rectangle  # noqa: PLC0415
        from planif import vue  # noqa: PLC0415

        self.figure, ax = plt.subplots(
            figsize=(self.affichage["largeur_figure"], self.affichage["hauteur_figure"]),
            dpi=self.affichage["dpi_figure"])
        self.figure.canvas.manager.set_window_title("Projet - grille du Lab 1 et obstacle")
        vue.cadrer_axes(ax, self.monde)
        vue.tracer_grille(ax, self.monde, self.affichage, avec_obstacle=True)

        cellules = self.monde.cellules_obstacle()
        if cellules:
            c0 = min(c[0] for c in cellules)
            l0 = min(c[1] for c in cellules)
            c1 = max(c[0] for c in cellules) + 1
            l1 = max(c[1] for c in cellules) + 1
            m = self.marge_cellules
            ax.add_patch(Rectangle((c0 - m, l0 - m), (c1 - c0) + 2 * m, (l1 - l0) + 2 * m,
                                   fill=False, linestyle="--", edgecolor="red", linewidth=1.2,
                                   zorder=3))
        (self._ligne,) = ax.plot([], [], "-", linewidth=1.5, color="tab:gray", zorder=2)
        self._point = ax.scatter([], [], marker="^", s=90, color="tab:cyan", zorder=4)
        (self._plan_ligne,) = ax.plot([], [], "--", linewidth=2, color="tab:purple", zorder=3)
        self._depart = ax.scatter([], [], marker="o", s=90, color="tab:green", zorder=5)
        self._but = ax.scatter([], [], marker="*", s=200, color="tab:red", zorder=5)
        plt.show(block=False)
        try:  # premier plan quelques secondes, sinon la fenetre s'ouvre derriere les autres
            fenetre = self.figure.canvas.manager.window
            fenetre.lift()
            fenetre.attributes("-topmost", True)
            fenetre.after(3000, lambda: fenetre.attributes("-topmost", False))
        except Exception:  # noqa: BLE001  (purement cosmetique)
            pass

    def maj_tortue(self, x: float, y: float) -> None:
        if self._a_ignorer > 0:
            self._a_ignorer -= 1
            return
        xg, yg = x / self.echelle, y / self.echelle
        if self._xs and abs(self._xs[-1] - xg) < 1e-9 and abs(self._ys[-1] - yg) < 1e-9:
            return
        self._xs.append(xg)
        self._ys.append(yg)
        if len(self._xs) > self.trace_max_points:
            del self._xs[:-self.trace_max_points]
            del self._ys[:-self.trace_max_points]
        if self._point is not None:
            self._point.set_offsets([[xg, yg]])
            self._ligne.set_data(self._xs, self._ys)

    def afficher_plan(self, depart: tuple[float, float], but: tuple[float, float],
                      chemin: list[tuple[float, float]]) -> None:
        """Montre le depart (vert), le but (rouge) et le chemin Theta* (violet). Unites turtlesim."""
        if self._plan_ligne is None:
            return
        e = self.echelle
        points = [depart] + list(chemin)
        self._plan_ligne.set_data([p[0] / e for p in points], [p[1] / e for p in points])
        self._depart.set_offsets([[depart[0] / e, depart[1] / e]])
        self._but.set_offsets([[but[0] / e, but[1] / e]])

    def pomper(self) -> None:
        if self.figure is None:
            return
        self.figure.canvas.draw_idle()
        self.figure.canvas.flush_events()

    def fermer(self) -> None:
        if self.figure is None:
            return
        import matplotlib.pyplot as plt  # noqa: PLC0415

        plt.close(self.figure)
        self.figure = None
