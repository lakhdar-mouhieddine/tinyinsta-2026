# TinyInsta passe-t-elle à l'échelle ? — Benchmark 2026

Rapport de benchmark de TinyInsta (Flask + Google App Engine + Firestore en mode Datastore).
Toutes les mesures ont été faites le 27/11/2026. Les journaux bruts sont dans `raw/`, les valeurs tracées dans `figures/*.csv`.

**Régénérer toutes les figures :**

```sh
bash make_figures.sh
```

---

## 1. Montage

| Élément | Valeur |
|---|---|
| Projet GCP | `tinyinsta-516018` |
| Région App Engine | `europe-west` (URL en `.ew.r.appspot.com`) |
| Runtime | Python 3.12, gunicorn 21.2.0 |
| Base | Firestore en mode Datastore, index composite `Post(author ASC, created DESC)` |
| Client de charge | Cloud Shell, Locust 2.47.0, boucle fermée, un utilisateur TinyInsta distinct par utilisateur Locust |
| Date | 27/11/2026, entre 18h30 et 20h20 UTC |

Versions déployées :

| Version | Classe | Scaling | Lancement gunicorn | Utilisée pour |
|---|---|---|---|---|
| `20261127t182936` (défaut) | F1 | automatique, max 10 | `gunicorn -b :$PORT main:app` | version rendue |
| `fixed1`, `fixed2`, `fixed4` | B1 | manuel, N = 1, 2, 4 | idem (1 worker sync) | parties 1, 2, 3 (avant) |
| `fixed1t8` | B1 | manuel, N = 1 | `--workers 1 --threads 8` (gthread) | partie 3 (après) |
| `fixed1t8b4` | B4 | manuel, N = 1 | `--workers 1 --threads 8` (gthread) | partie 3 (contrôle CPU) |

Scripts :

- `bench/run_part1.sh` : les 26 runs de la partie 1 (fixed1, `-u 1`, 30 s chacun)
- `bench/run_part2.sh N` : les 7 runs de la partie 2 pour une version `fixedN` (45 s chacun)
- `bench/run_capacity.sh VERSION DOSSIER` : même protocole que la partie 2, pour n'importe quelle version (partie 3)
- `deploy_fixed_threads.sh N T` / `deploy_fixed_threads_b4.sh N T` : variantes de `deploy_fixed.sh` avec T threads
- `bench/fig_part1.py`, `bench/fig_part2.py`, `bench/fig_part3.py` : calculs et figures
- `make_figures.sh` : lance les trois scripts de figures

Traitement des données : on garde les réponses HTTP 200. Pour les parties 2 et 3, on ignore les 5 premières secondes de chaque run (montée en charge, ouverture des connexions) ; le débit est le nombre de réponses 200 divisé par la durée de la fenêtre restante.

---

## 2. Résultats

### Partie 1 — Coût d'une requête

**Hypothèse.** Dans `get_timeline` (`main.py`), la timeline est obtenue par une seule requête :

```sql
SELECT * FROM Post WHERE author IN @authors ORDER BY created DESC LIMIT 20
```

où `authors` contient les followees de l'utilisateur **et l'utilisateur lui-même** (F + 1 auteurs). Si cette requête échoue, le code essaie la même requête avec l'API `query`, puis, en dernier recours, fait **une requête par auteur** dans une boucle `for`, et trie le résultat en Python.

- **U** : aucun effet attendu. La requête ne touche que les posts des auteurs de la liste ; grâce à l'index, le nombre total d'utilisateurs n'intervient pas.
- **P** : aucun effet attendu. L'index `(author, created DESC)` donne directement les posts les plus récents de chaque auteur et `LIMIT 20` arrête la lecture : les vieux posts ne sont jamais lus.
- **F** : le temps devrait augmenter avec F. Datastore exécute un `IN` comme une sous-requête par valeur, et limite `IN` à 30 valeurs. Au-delà, la requête échoue et on tombe dans la boucle : F + 1 requêtes séquentielles. On s'attend donc à un saut vers F = 30, puis à une croissance linéaire.

Protocole : version `fixed1`, 1 utilisateur Locust (`-u 1`), 30 s par jeu de données, une requête d'échauffement avant chaque run.

![Fig 1a](figures/fig1a.png)

*Fig. 1a — Temps serveur médian en fonction de U (P = 20, F = 20) et de P (U = 100, F = 20). fixed1, 1 instance, C = 1.*

![Fig 1b](figures/fig1b.png)

*Fig. 1b — Temps serveur médian et latence client médiane en fonction de F (U = 120, P = 20). fixed1, 1 instance, C = 1.*

| Jeu | Temps serveur médian (ms) | Latence client médiane (ms) |
|---|---|---|
| U = 100 / 1 000 / 10 000 | 34,3 / 35,4 / 34,4 | 48,7 / 51,2 / 51,1 |
| P = 10 / 20 / 100 / 1 000 | 32,4 / 34,3 / 32,9 / 34,6 | 47,7 / 48,7 / 48,5 / 51,6 |
| F = 5 → 25 | 31 à 34 | 50 à 57 |
| F = 30 | 631 | 649 |
| F = 100 | 2 148 | 2 175 |

**Interprétation.**

- **U et P : hypothèse confirmée.** Le temps serveur reste entre 32 et 35 ms quand U ou P est multiplié par 100. Les écarts (± 2 ms) sont du bruit.
- **F : hypothèse confirmée sur la forme, avec deux précisions.**
  1. En dessous de F = 30, F n'a **aucun** effet visible (31 → 34 ms entre F = 5 et F = 25). Les sous-requêtes du `IN` sont traitées côté Datastore en un seul appel, sans coût perceptible pour nous.
  2. La rupture a lieu à **F = 30** et pas à 31 : l'utilisateur est lui-même dans la liste des auteurs, donc F = 30 donne 31 valeurs, une de trop. Le temps est multiplié par 20 d'un coup (34 → 631 ms).
- Après la rupture, la croissance est **linéaire** : environ 20 ms par auteur. Ça colle avec le code : 31 × 20 ≈ 620 ms à F = 30, 101 × 21 ≈ 2 120 ms à F = 100. Les requêtes de la boucle sont faites l'une après l'autre ; chacune paie un aller-retour vers Datastore.
- On a aussi vérifié qu'il n'y a qu'une instance (`X-Instance`) et aucun échec sur les 26 runs.

**Part du réseau.** La différence latence client − temps serveur vaut environ **14 ms**, à peu près constante (13 à 19 ms). C'est ~28 % de la latence quand F est petit, moins de 1 % à F = 100. Ces 14 ms comprennent le réseau Cloud Shell ↔ App Engine, mais aussi le frontal Google, gunicorn/Flask et la sérialisation JSON : c'est un majorant de la part réseau.

**Entités lues et coût de 1 million de timelines.**

| Cas | Entités lues par timeline | Lectures pour 1 M timelines | Coût (à 0,06 $ / 100 000 lectures) |
|---|---|---|---|
| U quelconque, P quelconque, F < 30 | ≈ 20 posts + 1 lookup User = **21** | 21 M | ≈ **12,6 $** |
| F ≥ 30 | (F + 1) × 20 posts + 1 | (F + 1) × 20 M | ex. F = 100 : 2,02 G → ≈ **1 213 $** |

Le prix par lecture dépend de l'emplacement de la base ; nous avons pris le tarif de la grille Datastore pour notre emplacement. Le lookup du User est l'hypothèse de lecture de la liste des followees.

---

### Partie 2 — Capacité

**Hypothèse.** L'application est lancée avec `gunicorn -b :$PORT main:app`, sans option : gunicorn utilise alors **1 worker synchrone** (confirmé dans les logs : `Using worker: sync`). Une instance traite donc **une requête à la fois**. Sa capacité devrait être environ 1 / (temps d'une requête) ≈ 1 / 50 ms ≈ 20 req/s, atteinte dès C ≈ 2. Comme les instances ne partagent rien à part Datastore, et que Datastore n'est pas censé saturer à ce niveau, le débit max devrait être proportionnel à N.

Protocole : versions `fixed1`, `fixed2`, `fixed4` (B1, manual scaling), jeu `base` (U = 1000, P = 20, F = 20), C ∈ {1, 2, 4, 8, 16, 32, 64}, 45 s par run. Une version à la fois, arrêtée avant la suivante.

![Fig 2a](figures/fig2a.png)

*Fig. 2a — Débit (réponses 200 / s) en fonction de C, une courbe par N. Jeu base : U = 1000, P = 20, F = 20.*

![Fig 2b](figures/fig2b.png)

*Fig. 2b — Latence médiane mesurée et prédiction de la loi de Little (C / débit), en fonction de C.*

| N | Débit max (req/s) | Saturation vers | Instances vues (X-Instance) |
|---|---|---|---|
| 1 | ≈ 20 | C = 2 | 1 sur tous les runs |
| 2 | ≈ 50 | C = 4 à 8 | 2 sur tous les runs |
| 4 | ≈ 94 | C = 32 | 4 sur tous les runs |

**Point de saturation et capacité d'une instance.** Avec N = 1, le débit est déjà à 17 req/s pour C = 1 et ne dépasse jamais ~20 req/s ensuite. Au-delà, seule la latence augmente, proportionnellement à C (100 ms à C = 2, 3,5 s à C = 64) : les requêtes font la queue devant l'unique worker. Le temps serveur, lui, reste à ~30 ms quelle que soit C : la file d'attente est devant gunicorn, pas dans Datastore. La capacité d'une instance B1 est donc d'environ 20 à 24 req/s. La partie 3 montre que ce qui la limite réellement est le CPU de l'instance B1, et non le worker synchrone comme nous le pensions.

**Loi de Little.** Elle est vérifiée sur toute la plage, y compris bien au-delà de la saturation : par exemple N = 1, C = 64 : 64 / 18,1 = 3,54 s prédit, 3,52 s mesuré. C'est attendu en boucle fermée : une fois le débit plafonné à X_max, la latence vaut C / X_max et croît linéairement avec C. La prédiction est toujours un peu au-dessus de la médiane mesurée, car Little porte sur la latence **moyenne**, tirée vers le haut par quelques requêtes lentes.

**Passer de 1 à 4 instances.** Le rapport brut est 94 / 20 = 4,7, plus que 4. Ce n'est pas une vraie superlinéarité : à C = 1 (aucun parallélisme), une requête prenait 52 ms sur fixed1 contre ~40 ms sur fixed2 et fixed4. L'instance fixed1 était plus lente dans ce run (voir Validité). Rapporté à la capacité d'une instance « normale » (1 / 0,042 ≈ 24 req/s), on obtient ≈ 2× pour N = 2 et ≈ 3,9× pour N = 4. **Le débit est donc quasi proportionnel au nombre d'instances jusqu'à 4.** Datastore n'est pas un goulot à ce niveau : le temps serveur reste à ~28 ms même à N = 4, C = 64. Le seul goulot est la capacité de chaque instance.

---

### Partie 3 — Corriger et re-mesurer

**Goulot choisi** : la capacité d'une instance (≈ 20 req/s).

**Hypothèse et correction.** Puisqu'une instance n'a qu'un worker synchrone et que chaque requête attend Datastore, on lance gunicorn avec des threads : `gunicorn -b :$PORT --workers 1 --threads 8 main:app`. Des threads plutôt que des workers parce que B1 a très peu de mémoire. On s'attend à ce que le débit d'une instance soit multiplié tant que le CPU n'est pas saturé.

Protocole : exactement celui de la partie 2 pour N = 1 (jeu base, C de 1 à 64, 45 s). La version « avant » (`fixed1`) a été remesurée dans la même session, juste avant la version « après » (`fixed1t8`, déployée avec `--no-promote`), pour que les deux soient comparables. Les logs confirment `Using worker: sync` pour fixed1 et `Using worker: gthread` pour fixed1t8.

![Fig 3](figures/fig3.png)

*Fig. 3 — Débit et latence médiane en fonction de C, N = 1, jeu base. Avant (1 worker sync, B1), après (8 threads, B1), et contrôle (8 threads, B4).*

| Version | Débit max (req/s) |
|---|---|
| Avant : 1 worker sync, B1 | ≈ 22 |
| Après : 8 threads, B1 | ≈ 24 |
| Contrôle : 8 threads, B4 (4× CPU) | ≈ 85 |

**Interprétation.**

- **L'hypothèse est réfutée** : avec 8 threads sur B1, le débit ne bouge pas (22 → 24 req/s), alors que les threads sont bien actifs.
- **Ce qu'on avait manqué** : si l'instance passait son temps à attendre Datastore, les threads auraient multiplié le débit. Comme ce n'est pas le cas, c'est le **CPU** qui limite. B1 est une toute petite instance (600 MHz), et les threads Python se partagent un seul cœur à cause du GIL. Chaque requête consomme du CPU dans Flask, gRPC, le décodage protobuf des 20 entités et la sérialisation JSON : environ 1 / 23 ≈ 43 ms de CPU par requête, ce qui sature la B1.
- **Contrôle** : en ne changeant que la classe d'instance (B1 → B4, 4× plus de CPU, toujours 8 threads), le débit passe de ~24 à ~85 req/s, soit ≈ 3,6×. Ça confirme le mécanisme. On voit aussi que les threads servent sur B4 : à C = 2, latence 37 ms mais débit 51 req/s, alors qu'un seul worker sync ne pourrait pas dépasser 1 / 0,037 ≈ 27 req/s.
- Le premier run B4 (C = 1), lancé juste après le déploiement, a reçu en majorité des HTTP 500 (3 588 sur 3 997). Il est conservé dans `raw/part3/after_b4/c1_failed_first_run.csv` et a été refait (0 échec, 28 req/s). Voir Validité.

**Ce que coûte la correction.**

- **Threads seuls** : gratuit et simple (une option dans `entrypoint`), aucun impact sur la cohérence (la logique ne change pas ; le client `google-cloud-datastore` est utilisable depuis plusieurs threads). Mais aucun gain sur B1.
- **B4** : une instance B4 coûte environ 4 fois une B1. Le coût par requête reste donc à peu près le même ; on gagne surtout en latence sous charge et en nombre d'instances à gérer. Ajouter des instances B1 (partie 2) donne un gain comparable pour le même prix.
- **Pas corrigé ici** : le goulot F ≥ 30. La correction naturelle serait de découper la liste d'auteurs en paquets de 30 et de faire ces `IN` en parallèle, puis de fusionner. C'est plus de code, et ça multiplie quand même les lectures par le nombre de paquets.

---

## 3. Tableau des verdicts

| Dimension | Passe à l'échelle ? | Jusqu'où ? | Pourquoi (mécanisme) | Preuve |
|---|---|---|---|---|
| Utilisateurs (U) | **Oui** | Testé jusqu'à 10 000 (× 100), temps constant ~35 ms | La requête ne lit que les posts des auteurs suivis, via l'index ; U n'intervient pas | Fig. 1a |
| Posts par utilisateur (P) | **Oui** | Testé jusqu'à 1 000 (× 100), temps constant ~33 ms | Index `(author, created DESC)` + `LIMIT 20` : seuls les 20 posts les plus récents sont lus | Fig. 1a |
| Followees (F) | **Non** | Constant jusqu'à F = 25, rupture à F = 30 (× 20), puis ~20 ms par followee | `IN` limité à 30 valeurs (F + 1 auteurs) → repli sur une requête par auteur, séquentielle | Fig. 1b |
| Instances (N) | **Oui** (quasi linéaire) | Testé jusqu'à 4 : ≈ 3,9× la capacité d'une instance | Instances indépendantes, Datastore non saturé (temps serveur constant). Capacité par instance limitée par le CPU de B1 (~20–24 req/s) | Fig. 2a, Fig. 3 |

---

## 4. Validité

**Combien d'instances ont réellement servi chaque mesure ?** On compte les valeurs distinctes de l'en-tête `X-Instance` dans les réponses 200 de chaque run (colonne `instances_seen` des CSV). Partie 1 : 1 instance sur les 26 runs. Partie 2 : exactement N (1, 2 ou 4) sur chacun des 21 runs. Partie 3 : 1 instance sur chaque run. C'est ce qu'on attendait avec le manual scaling.

**Les runs sont-ils indépendants ? L'ordre influence-t-il les résultats ?** Pas complètement. Dans la partie 2, fixed1 a mesuré ~52 ms par requête à C = 1, contre ~40 ms pour fixed2 et fixed4, et ~43 ms pour le même fixed1 remesuré une heure plus tard (partie 3). Une même configuration varie donc de 10 à 25 % d'un déploiement ou d'une heure à l'autre (placement de l'instance, état du frontal). C'est pour ça que, dans la partie 3, l'avant et l'après ont été mesurés dans la même session, l'un juste après l'autre. Autre effet d'ordre : la première requête après un déploiement ou un `start` est lente (démarrage à froid). Nous faisons une requête d'échauffement avant chaque run, et ignorons les 5 premières secondes en partie 2 et 3. Le seul run touché malgré ça est le premier run B4, lancé juste après le déploiement, qui a été refait. Chaque run ne dure que 30 à 45 s, ce qui limite la précision sur les débits (± 1 à 2 req/s).

**Quelle part de la latence est due au réseau ?** Environ 14 ms (latence client − temps serveur), stable. Voir partie 1. Sous charge, l'écart grandit, mais c'est de l'attente dans la file de l'instance, pas du réseau.

**Qu'avez-vous compté comme un échec ? Quels codes HTTP ?** Tout ce qui n'est pas un HTTP 200 compte comme échec. Codes observés : 200 sur tous les runs des parties 1 et 2. En partie 3, quelques requêtes avec STATUS 0 et l'erreur `gaierror(-2, 'Name or service not known')` : ce sont des **échecs DNS côté client (Cloud Shell)** au moment où 16 à 64 connexions s'ouvrent en même temps, pas des erreurs du serveur. Elles tombent dans les 5 premières secondes, que nous ignorons. Une seule exception : le premier run B4 à C = 1, lancé juste après le déploiement de `fixed1t8b4`, a reçu **3 588 réponses HTTP 500 et 409 réponses 200**. Ces 500 étaient très rapides, d'où un nombre de requêtes anormalement élevé. Nous l'interprétons comme une instance pas encore prête juste après le déploiement. Le run est conservé dans `raw/part3/after_b4/c1_failed_first_run.csv`. Il a été refait après un redémarrage de la version et une minute d'attente : 0 échec, 28 req/s, latence médiane 33 ms. Tous les autres runs n'ont eu que des 200. (Avant les mesures, l'application renvoyait aussi des 500 tant que l'index n'était pas prêt : `The index for this query is not ready to serve`.)

**La mesure exerce-t-elle le bon chemin de code ?**

- Chaque réponse porte `X-Instance` et `Server-Timing`, ce qui prouve qu'on interroge bien la version visée (sinon App Engine renvoie silencieusement la version par défaut).
- Les jeux de données ont été vérifiés : aucun post dupliqué dans les timelines (un premier seed de `base` lancé deux fois avait doublé les posts ; il a été purgé et refait avant toute mesure).
- Le passage dans la boucle de repli pour F ≥ 30 n'est pas instrumenté directement. Il est démontré par le saut de temps à F = 30 et par la pente de ~20 ms par auteur, qui correspond exactement à F + 1 requêtes séquentielles.
- Pour la partie 3, les logs App Engine confirment le type de worker : `Using worker: sync` pour fixed1, `Using worker: gthread` pour fixed1t8.

**Combien la campagne a-t-elle coûté ?** Voir section 5.

---

## 5. Coût de la campagne

Estimation à partir des journaux :

| Poste | Volume | Détail |
|---|---|---|
| Écritures Datastore | ≈ 440 000 entités | ≈ 400 000 pour les jeux de données + le jeu `base` écrit deux fois puis purgé |
| Lectures Datastore | ≈ 2 M entités | Partie 1 : ≈ 120 000 (F < 30) + ≈ 375 000 (F ≥ 30) ; partie 2 : ≈ 34 000 timelines × 21 ≈ 720 000 ; partie 3 : ≈ 35 000 timelines × 21 ≈ 735 000 |
| Heures d'instance | ≈ 3 h équivalent B1 | fixed1/2/4 et fixed1t8 en B1, fixed1t8b4 en B4 (≈ 4× le prix), plus la version par défaut F1 |

Coût réel relevé sur la page Facturation le 27/11/2026 à 21h45 : **0,95 €** de crédits consommés (269,43 € → 268,48 €). C'est moins que notre estimation (≈ 2 à 2,5 $, calculée au tarif plein : lectures ≈ 1,2 $, écritures ≈ 0,8 $, instances ≈ 0,3 $), car une partie est couverte par les quotas gratuits quotidiens (Datastore, heures d'instance), et les dernières heures peuvent ne pas être encore facturées (jusqu'à 24 h de retard). Les mesures ont été payées avec les crédits de l'essai gratuit Google Cloud (et non avec les 50 € de crédits fournis par l'université, qui n'ont pas été utilisés). Alerte budgétaire configurée à 20 $.

Après la correction, toutes les versions `fixed*` ont été arrêtées. La version par défaut et les jeux de données sont gardés jusqu'à la fin de la correction, puis seront supprimés (`gcloud app versions delete`, `seed_exact.py --purge`).
