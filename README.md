# TinyInsta passe-t-elle à l'échelle ? — Benchmark 2026

Rapport de benchmark de TinyInsta (Flask + Google App Engine + Firestore en mode Datastore), rendu individuel.
Les journaux bruts sont dans `raw/` et les valeurs tracées dans `figures/*.csv`.

**Pour régénérer toutes les figures :**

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
| Date des mesures | 27/11/2026 |

Versions que j'ai déployées :

| Version | Classe | Scaling | Lancement gunicorn | Utilisée pour |
|---|---|---|---|---|
| `20261127t182936` (défaut) | F1 | automatique, max 10 | `gunicorn -b :$PORT main:app` | version rendue |
| `fixed1`, `fixed2`, `fixed4` | B1 | manuel, N = 1, 2, 4 | idem (1 worker sync) | parties 1, 2, 3 (avant) |
| `fixed1t8` | B1 | manuel, N = 1 | `--workers 1 --threads 8` (gthread) | partie 3 (après) |
| `fixed1t8b4` | B4 | manuel, N = 1 | `--workers 1 --threads 8` (gthread) | partie 3 (contrôle CPU) |

Mes scripts :

- `bench/run_part1.sh` : les 26 runs de la partie 1 (fixed1, `-u 1`, 30 s chacun)
- `bench/run_part2.sh N` : les 7 runs de la partie 2 pour la version `fixedN` (45 s chacun)
- `bench/run_capacity.sh VERSION DOSSIER` : le même protocole que la partie 2, sur n'importe quelle version (je m'en sers pour la partie 3)
- `deploy_fixed_threads.sh N T` et `deploy_fixed_threads_b4.sh N T` : des copies de `deploy_fixed.sh` avec T threads
- `bench/fig_part1.py`, `bench/fig_part2.py`, `bench/fig_part3.py` : calculs et figures
- `make_figures.sh` : lance les trois scripts de figures

Traitement des données : je ne garde que les réponses HTTP 200. Pour les parties 2 et 3, j'ignore les 5 premières secondes de chaque run (montée en charge et ouverture des connexions). Le débit, c'est le nombre de réponses 200 divisé par la durée de la fenêtre restante.

---

## 2. Résultats

### Partie 1 — Coût d'une requête

**Hypothèse.** En lisant `get_timeline` dans `main.py`, j'ai vu que la timeline est obtenue par une seule requête :

```sql
SELECT * FROM Post WHERE author IN @authors ORDER BY created DESC LIMIT 20
```

`authors` contient les followees de l'utilisateur **et l'utilisateur lui-même**, donc F + 1 auteurs. Le code prévoit trois chemins : d'abord cette requête en GQL, sinon la même requête avec l'API `query` (`add_filter('author', 'IN', follows)`), et si ça échoue encore, **une requête par auteur** dans une boucle `for`, triée ensuite en Python.

En vérifiant, j'ai découvert que le premier chemin (GQL) n'est **jamais exécuté** : la bibliothèque `google-cloud-datastore` installée n'a pas de méthode `gql`, donc `hasattr(client, 'gql')` vaut `False` (vérifié dans Cloud Shell avec `python3 -c "from google.cloud import datastore; print(hasattr(datastore.Client, 'gql'))"`). Le chemin réel est donc la requête `IN` de l'API `query`, puis la boucle de repli si elle échoue. Les logs App Engine le confirment : le warning émis vient de `main.py:62`, la ligne `query.add_filter('author', 'IN', follows)`.

Ce que j'attendais :

- **U** : aucun effet. La requête ne regarde que les posts des auteurs de la liste, et avec l'index, le nombre total d'utilisateurs ne compte pas.
- **P** : aucun effet non plus. L'index `(author, created DESC)` donne directement les posts les plus récents de chaque auteur, et `LIMIT 20` arrête la lecture. Les vieux posts ne sont jamais lus.
- **F** : un temps qui augmente avec F. Datastore exécute un `IN` comme une sous-requête par valeur, et il limite `IN` à 30 valeurs. Au-delà, la requête doit échouer et le code doit passer dans la boucle, avec F + 1 requêtes l'une après l'autre. Je m'attendais donc à un saut autour de F = 30, puis à une croissance linéaire.

Protocole : version `fixed1`, 1 utilisateur Locust (`-u 1`), 30 s par jeu de données, avec une requête d'échauffement avant chaque run.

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

- **U et P : hypothèse confirmée.** Le temps serveur reste entre 32 et 35 ms alors que U ou P est multiplié par 100. Les petits écarts (± 2 ms) sont du bruit.
- **F : hypothèse confirmée sur la forme, mais avec deux choses que je n'avais pas vues.**
  1. En dessous de F = 30, F n'a **aucun** effet visible (31 → 34 ms entre F = 5 et F = 25). Les sous-requêtes du `IN` sont traitées côté Datastore en un seul appel, et ça ne coûte rien de perceptible.
  2. La rupture arrive à **F = 30** et pas à 31. C'est parce que l'utilisateur est lui-même dans la liste des auteurs : à F = 30, il y a 31 valeurs, une de trop. Le temps est multiplié par 20 d'un coup (34 → 631 ms).

  Comme `main.py` avale l'erreur (`except Exception`), elle n'apparaît ni dans les réponses HTTP ni dans les logs. Je l'ai donc reproduite directement sur ma base, avec la même requête que `main.py` et 30 puis 31 auteurs du jeu `f30` (résultat dans `raw/verify/in_limit.txt`) :

  ```
  30 values -> OK, 20 posts
  31 values -> ERROR: 400 IN supports up to 30 values. There are 31 values in the IN filter in your query.
  ```

  La limite est donc mesurée, pas seulement supposée : à 31 valeurs, Datastore refuse la requête, et le code passe dans la boucle de repli.
- Après la rupture, la croissance est bien **linéaire** : à peu près 20 ms par auteur. Ça colle avec le code : 31 × 20 ≈ 620 ms à F = 30, et 101 × 21 ≈ 2 120 ms à F = 100. Les requêtes de la boucle sont faites l'une après l'autre, et chacune paie un aller-retour vers Datastore.
- J'ai aussi vérifié qu'une seule instance a répondu (`X-Instance`) et qu'il n'y a eu aucun échec sur les 26 runs.

**Part du réseau.** La différence entre latence client et temps serveur est d'environ **14 ms**, assez stable (13 à 19 ms). Ça fait ~28 % de la latence quand F est petit, et moins de 1 % à F = 100. Ces 14 ms ne sont pas que du réseau : il y a aussi le frontal Google, gunicorn/Flask et la sérialisation JSON. C'est donc un majorant de la part réseau.

**Entités lues et coût de 1 million de timelines.**

Je n'ai pas voulu me contenter du calcul : j'ai exécuté le vrai `get_timeline` de `main.py` dans Cloud Shell, en enveloppant le client Datastore pour compter les lectures par clé, les requêtes et les posts renvoyés (résultat dans `raw/verify/reads_per_timeline.txt`) :

| Utilisateur | Lectures par clé | Requêtes réussies | Requêtes en échec | Posts lus | Entités lues |
|---|---|---|---|---|---|
| `base_u00000` (U = 1000, P = 20, F = 20) | 1 | 1 | 0 | 20 | **21** |
| `u10000_u00000` (U = 10 000) | 1 | 1 | 0 | 20 | **21** |
| `p1000_u00000` (P = 1000) | 1 | 1 | 0 | 20 | **21** |
| `f25_u00000` (F = 25) | 1 | 1 | 0 | 20 | **21** |
| `f30_u00000` (F = 30) | 1 | 31 | 1 | 620 | **621** |
| `f50_u00000` (F = 50) | 1 | 51 | 1 | 1 020 | **1 021** |
| `f100_u00000` (F = 100) | 1 | 101 | 1 | 2 020 | **2 021** |

Ça confirme exactement le modèle : 1 lecture de l'utilisateur + 20 posts tant que F + 1 ≤ 30, puis, à partir de F = 30, une requête `IN` refusée suivie de F + 1 requêtes de 20 posts chacune, donc 1 + 20 × (F + 1) entités.

| Cas | Entités lues par timeline | Lectures pour 1 M timelines | Coût (à 0,06 $ / 100 000 lectures) |
|---|---|---|---|
| U quelconque, P quelconque, F < 30 | ≈ 20 posts + 1 lookup User = **21** | 21 M | ≈ **12,6 $** |
| F ≥ 30 | (F + 1) × 20 posts + 1 | (F + 1) × 20 M | ex. F = 100 : 2,02 G → ≈ **1 213 $** |

Le prix par lecture dépend de l'emplacement de la base ; j'ai pris le tarif public de la grille Datastore, sans vérifier le tarif exact de ma région. Le « + 1 » correspond à la lecture de l'utilisateur pour récupérer sa liste de followees.

---

### Partie 2 — Capacité

**Hypothèse.** L'application est lancée avec `gunicorn -b :$PORT main:app`, sans aucune option. Dans ce cas gunicorn utilise **un seul worker synchrone**, ce que j'ai confirmé dans les logs (`Using worker: sync`). Une instance ne traite donc **qu'une requête à la fois**. Je m'attendais à une capacité d'environ 1 / (temps d'une requête) ≈ 1 / 50 ms ≈ 20 req/s par instance, atteinte dès C ≈ 2. Et comme les instances ne partagent rien à part Datastore, qui ne devrait pas saturer à ce niveau, le débit max devrait être proportionnel à N.

Protocole : versions `fixed1`, `fixed2`, `fixed4` (B1, manual scaling), jeu `base` (U = 1000, P = 20, F = 20), C ∈ {1, 2, 4, 8, 16, 32, 64}, 45 s par run. J'ai fait une version à la fois, et je l'ai arrêtée avant de passer à la suivante.

![Fig 2a](figures/fig2a.png)

*Fig. 2a — Débit (réponses 200 / s) en fonction de C, une courbe par N. Jeu base : U = 1000, P = 20, F = 20.*

![Fig 2b](figures/fig2b.png)

*Fig. 2b — Latence médiane mesurée et prédiction de la loi de Little (C / débit), en fonction de C.*

| N | Débit max (req/s) | Saturation vers | Instances vues (X-Instance) |
|---|---|---|---|
| 1 | ≈ 20 | C = 2 | 1 sur tous les runs |
| 2 | ≈ 50 | C = 4 à 8 | 2 sur tous les runs |
| 4 | ≈ 94 | C = 32 | 4 sur tous les runs |

**Point de saturation et capacité d'une instance.** Avec N = 1, le débit est déjà à 17 req/s pour C = 1 et ne dépasse jamais ~20 req/s ensuite. Après, seule la latence augmente, proportionnellement à C (100 ms à C = 2, 3,5 s à C = 64) : les requêtes font la queue devant l'unique worker. Le temps serveur, lui, reste à ~30 ms quel que soit C, donc la file d'attente est devant gunicorn, pas dans Datastore. Une instance B1 tient environ 20 à 24 req/s. À ce stade je pensais que c'était le worker synchrone qui limitait ; la partie 3 m'a montré que c'est en fait le CPU de la B1.

**Loi de Little.** Elle est vérifiée sur toute la plage, y compris bien après la saturation. Par exemple pour N = 1, C = 64 : 64 / 18,1 = 3,54 s prédit, 3,52 s mesuré. C'est normal en boucle fermée : une fois le débit bloqué à X_max, la latence vaut C / X_max et grandit linéairement avec C. La prédiction est toujours un peu au-dessus de la médiane mesurée, parce que Little parle de la latence **moyenne**, et quelques requêtes lentes tirent la moyenne vers le haut.

**Passer de 1 à 4 instances.** Le rapport brut est 94 / 20 = 4,7, donc plus que 4, ce qui m'a d'abord surpris. En regardant C = 1 (où il n'y a aucun parallélisme), j'ai vu qu'une requête prenait 52 ms sur fixed1 contre ~40 ms sur fixed2 et fixed4 : l'instance fixed1 était simplement plus lente pendant ce run (voir Validité). Si je compare à la capacité d'une instance « normale » (1 / 0,042 ≈ 24 req/s), j'obtiens ≈ 2× pour N = 2 et ≈ 3,9× pour N = 4. **Le débit est donc quasi proportionnel au nombre d'instances, au moins jusqu'à 4.** Datastore n'est pas un goulot ici : le temps serveur reste à ~28 ms même à N = 4, C = 64. Ce qui limite, c'est la capacité de chaque instance.

---

### Partie 3 — Corriger et re-mesurer

**Goulot choisi** : la capacité d'une instance (≈ 20 req/s).

**Hypothèse et correction.** Vu qu'une instance n'a qu'un worker synchrone et que chaque requête attend Datastore, j'ai lancé gunicorn avec des threads : `gunicorn -b :$PORT --workers 1 --threads 8 main:app`. J'ai choisi des threads plutôt que plusieurs workers parce que B1 a très peu de mémoire. Je m'attendais à ce que le débit d'une instance soit multiplié, tant que le CPU suit.

Protocole : exactement celui de la partie 2 pour N = 1 (jeu base, C de 1 à 64, 45 s). J'ai remesuré la version « avant » (`fixed1`) juste avant la version « après » (`fixed1t8`, déployée avec `--no-promote`), pour que les deux soient mesurées dans les mêmes conditions. Les logs confirment `Using worker: sync` pour fixed1 et `Using worker: gthread` pour fixed1t8.

![Fig 3](figures/fig3.png)

*Fig. 3 — Débit et latence médiane en fonction de C, N = 1, jeu base. Avant (1 worker sync, B1), après (8 threads, B1), et contrôle (8 threads, B4).*

| Version | Débit max (req/s) |
|---|---|
| Avant : 1 worker sync, B1 | ≈ 22 |
| Après : 8 threads, B1 | ≈ 24 |
| Contrôle : 8 threads, B4 (4× CPU) | ≈ 85 |

**Interprétation.**

- **Mon hypothèse est réfutée** : avec 8 threads sur B1, le débit ne bouge quasiment pas (22 → 24 req/s), alors que les threads sont bien actifs.
- **Ce que j'avais manqué** : si l'instance passait vraiment son temps à attendre Datastore, les threads auraient multiplié le débit. Comme ce n'est pas le cas, c'est le **CPU** qui limite. B1 est une toute petite instance (600 MHz), et les threads Python se partagent un seul cœur à cause du GIL. Chaque requête consomme du CPU dans Flask, gRPC, le décodage protobuf des 20 entités et la sérialisation JSON : environ 1 / 23 ≈ 43 ms de CPU par requête, ce qui suffit à saturer la B1.
- **Contrôle** : pour vérifier, j'ai changé uniquement la classe d'instance (B1 → B4, 4× plus de CPU, toujours 8 threads). Le débit passe de ~24 à ~85 req/s, soit ≈ 3,6×, ce qui confirme que c'est bien le CPU. On voit aussi que les threads servent sur B4 : à C = 2, la latence est de 37 ms mais le débit est de 51 req/s, alors qu'un seul worker sync ne pourrait pas dépasser 1 / 0,037 ≈ 27 req/s.
- Le premier run B4 (C = 1), lancé juste après le déploiement, a reçu surtout des HTTP 500 (3 588 sur 3 997). Je l'ai gardé dans `raw/part3/after_b4/c1_failed_first_run.csv` et je l'ai refait (0 échec, 28 req/s). Voir Validité.

**Ce que coûte la correction.**

- **Threads seuls** : gratuit et simple (une option dans `entrypoint`), sans impact sur la cohérence des données puisque le chemin mesuré est en lecture seule. Par contre, le client Datastore global de `main.py` est maintenant partagé entre 8 threads ; je n'ai pas vérifié que c'est sûr, même si je n'ai vu aucune erreur pendant les mesures. Et aucun gain sur B1.
- **B4** : une instance B4 coûte environ 4 fois une B1, donc le coût par requête reste à peu près le même. On gagne surtout en latence sous charge et en nombre d'instances à gérer. Ajouter des instances B1 (partie 2) donne un gain comparable pour le même prix.
- **Ce que je n'ai pas corrigé** : le goulot F ≥ 30. La correction logique serait de découper la liste d'auteurs en paquets de 30, de lancer ces `IN` en parallèle et de fusionner les résultats. C'est plus de code, et ça multiplie quand même les lectures par le nombre de paquets.

---

## 3. Tableau des verdicts

| Dimension | Passe à l'échelle ? | Jusqu'où ? | Pourquoi (mécanisme) | Preuve |
|---|---|---|---|---|
| Utilisateurs (U) | **Oui** | Testé jusqu'à 10 000 (× 100), temps constant ~35 ms | La requête ne lit que les posts des auteurs suivis, via l'index ; U n'intervient pas | Fig. 1a |
| Posts par utilisateur (P) | **Oui** | Testé jusqu'à 1 000 (× 100), temps constant ~33 ms | Index `(author, created DESC)` + `LIMIT 20` : seuls les 20 posts les plus récents sont lus | Fig. 1a |
| Followees (F) | **Non** | Constant jusqu'à F = 25, rupture à F = 30 (× 20), puis ~20 ms par followee | `IN` limité à 30 valeurs (F + 1 auteurs, erreur `400` mesurée) → repli sur une requête par auteur, séquentielle | Fig. 1b, `raw/verify/in_limit.txt` |
| Instances (N) | **Oui** (quasi linéaire) | Testé jusqu'à 4 : ≈ 3,9× la capacité d'une instance | Instances indépendantes, Datastore non saturé (temps serveur constant). Capacité par instance limitée par le CPU de B1 (~20–24 req/s) | Fig. 2a, Fig. 3 |

---

## 4. Validité

**Combien d'instances ont réellement servi chaque mesure ?** Je compte les valeurs distinctes de l'en-tête `X-Instance` dans les réponses 200 de chaque run (colonne `instances_seen` des CSV). Partie 1 : 1 instance sur les 26 runs. Partie 2 : exactement N (1, 2 ou 4) sur chacun des 21 runs. Partie 3 : 1 instance sur chaque run. C'est bien ce que j'attendais avec le manual scaling.

**Mes runs sont-ils indépendants ? L'ordre influence-t-il les résultats ?** Pas complètement. Dans la partie 2, fixed1 a mis ~52 ms par requête à C = 1, contre ~40 ms pour fixed2 et fixed4, et ~43 ms pour ce même fixed1 remesuré une heure plus tard (partie 3). Une même configuration peut donc varier de 10 à 25 % d'un déploiement ou d'un moment à l'autre (placement de l'instance, état du frontal). C'est pour ça que, dans la partie 3, j'ai mesuré l'avant et l'après l'un juste après l'autre. Autre effet d'ordre : la première requête après un déploiement ou un `start` est lente (démarrage à froid). Je fais une requête d'échauffement avant chaque run, et j'ignore les 5 premières secondes en parties 2 et 3. Le seul run touché malgré ça est le premier run B4, lancé juste après le déploiement, que j'ai refait. Enfin, chaque run ne dure que 30 à 45 s, ce qui limite la précision sur les débits (± 1 à 2 req/s).

**Quelle part de la latence est due au réseau ?** Environ 14 ms (latence client − temps serveur), stable. Voir partie 1. Sous charge, l'écart augmente, mais c'est de l'attente dans la file de l'instance, pas du réseau.

**Qu'ai-je compté comme un échec ? Quels codes HTTP ?** Tout ce qui n'est pas un HTTP 200 est un échec. Sur les parties 1 et 2, je n'ai eu que des 200. En partie 3, il y a quelques requêtes avec STATUS 0 et l'erreur `gaierror(-2, 'Name or service not known')`. Ce sont des **échecs DNS côté client (Cloud Shell)**, au moment où 16 à 64 connexions s'ouvrent en même temps, pas des erreurs du serveur. Elles tombent dans les 5 premières secondes, que j'ignore. La seule vraie exception est le premier run B4 à C = 1, lancé juste après le déploiement de `fixed1t8b4` : **3 588 réponses HTTP 500 et 409 réponses 200**. Ces 500 étaient très rapides, d'où le nombre de requêtes anormalement élevé. Les logs de `fixed1t8b4` ne contiennent aucune erreur applicative (aucune entrée de sévérité ERROR) : les 500 ne viennent donc pas du code de l'application. Je pense qu'ils ont été renvoyés par App Engine avant que l'instance soit prête, mais je ne l'ai pas prouvé. J'ai gardé ce run dans `raw/part3/after_b4/c1_failed_first_run.csv` et je l'ai refait après un redémarrage de la version et une minute d'attente : 0 échec, 28 req/s, latence médiane 33 ms. Tous les autres runs n'ont eu que des 200. (Avant de commencer les mesures, l'application renvoyait aussi des 500 tant que l'index n'était pas prêt : `The index for this query is not ready to serve`.)

**Ma mesure exerce-t-elle bien le chemin de code que je crois ?**

- Chaque réponse porte `X-Instance` et `Server-Timing`, ce qui prouve que j'interroge bien la version visée (sinon App Engine renvoie silencieusement la version par défaut).
- J'ai vérifié les jeux de données : aucun post en double dans les timelines. Au début, j'avais lancé le seed de `base` deux fois par erreur, ce qui avait doublé les posts ; je l'ai purgé et refait avant toute mesure.
- La branche GQL de `get_timeline` n'est jamais exécutée : `hasattr(client, 'gql')` vaut `False` avec la bibliothèque installée (vérifié). La requête réellement exécutée est le `IN` de l'API `query` (`main.py:62`, visible dans les warnings des logs App Engine).
- La cause du passage dans la boucle de repli pour F ≥ 30 est mesurée : la même requête `IN` réussit avec 30 auteurs et échoue avec 31 (`400 IN supports up to 30 values`, voir `raw/verify/in_limit.txt`). Le passage lui-même dans la boucle n'est pas instrumenté dans l'application ; il est confirmé par le saut de temps à F = 30 et par la pente de ~20 ms par auteur, qui correspond à F + 1 requêtes séquentielles.
- Le nombre d'entités lues par timeline est mesuré en exécutant le vrai `get_timeline` avec un compteur (`raw/verify/reads_per_timeline.txt`) : 21 pour F < 30 quels que soient U et P, puis 621 / 1 021 / 2 021 pour F = 30 / 50 / 100, avec exactement une requête en échec (le `IN` refusé) dans ces trois cas.
- Pour la partie 3, les logs App Engine confirment le type de worker : `Using worker: sync` pour fixed1, `Using worker: gthread` pour fixed1t8.

**Combien la campagne a-t-elle coûté ?** Voir section 5.

---

## 5. Coût de la campagne

Mon estimation à partir des journaux :

| Poste | Volume | Détail |
|---|---|---|
| Écritures Datastore | ≈ 440 000 entités | ≈ 400 000 pour les jeux de données + le jeu `base` écrit deux fois puis purgé |
| Lectures Datastore | ≈ 2 M entités | Partie 1 : ≈ 120 000 (F < 30) + ≈ 375 000 (F ≥ 30) ; partie 2 : ≈ 34 000 timelines × 21 ≈ 720 000 ; partie 3 : ≈ 35 000 timelines × 21 ≈ 735 000 |
| Heures d'instance | ≈ 3 h équivalent B1 | fixed1/2/4 et fixed1t8 en B1, fixed1t8b4 en B4 (≈ 4× le prix), plus la version par défaut F1 |

Coût réel relevé sur la page Facturation : **0,95 €** de crédits consommés (269,43 € → 268,48 €). C'est moins que mon estimation (≈ 2 à 2,5 $ au tarif plein : lectures ≈ 1,2 $, écritures ≈ 0,8 $, instances ≈ 0,3 $), parce qu'une partie est couverte par les quotas gratuits quotidiens (Datastore, heures d'instance), et que les dernières heures peuvent ne pas encore être facturées (jusqu'à 24 h de retard). Alerte budgétaire configurée à 20 $.

À la fin des mesures, j'ai arrêté toutes les versions `fixed*`. Je garde la version par défaut et les jeux de données jusqu'à la fin de la correction ; je les supprimerai ensuite (`gcloud app versions delete`, `seed_exact.py --purge`).
