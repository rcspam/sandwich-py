<img src="docs/icon.svg" alt="Un sandwich avec une page PDF dedans" width="128">

# sandwich-py

[English](README.md) | **Français**

Transforme des scans et des photos de pages imprimées en PDF où l'on peut
chercher, et en fichiers texte.

Un scan est une simple image. Vous y voyez des mots, mais l'ordinateur ne les voit
pas : impossible de les chercher, de les sélectionner ou de les copier. Ce script
lit les pages à votre place et vous donne deux fichiers :

- un **PDF** de vos pages, avec du vrai texte caché derrière l'image. Il ressemble à
  votre scan, ou sort en noir sur blanc si vous ajoutez `--brighten` ;
- un **fichier texte** disposé comme la page, avec ses paragraphes, ses vers et ses
  tableaux.

Tout se passe sur votre ordinateur. Rien n'est envoyé sur internet, et vos fichiers
d'origine ne sont jamais modifiés.

## Exemples

De gauche à droite : le scan, le PDF, le PDF avec `--brighten`, et le fichier texte. Le
texte est le même avec ou sans `--brighten`. Les bords vides autour des pages sont rognés
sur ces images. Les options sont expliquées plus bas.

![Une photo sombre d'une page anglaise, le PDF tel quel et en noir sur blanc, et le texte](docs/preview-english.webp)

**Anglais.** Une photo sombre, prise de travers. Le script trouve la page sur la table, la
découpe et en refait un rectangle. 99 % des lettres sont justes.

```bash
python3 sandwich.py -t -l eng -o out samples/hard/english-dark.jpg
```

En noir sur blanc :

```bash
python3 sandwich.py -t --brighten -l eng -o out samples/hard/english-dark.jpg
```

![Le scan penché d'une page française, le PDF tel quel et en noir sur blanc, et le texte](docs/preview-french.webp)

**Français.** Une page de théâtre, scannée très penchée. Le script la redresse tout seul.
99,6 % des lettres sont justes.

```bash
python3 sandwich.py -t -o out samples/hard/crooked.jpg
```

En noir sur blanc :

```bash
python3 sandwich.py -t --brighten -o out samples/hard/crooked.jpg
```

![La photo d'une page allemande en gothique, le PDF tel quel et en noir sur blanc, et le texte](docs/preview-german.webp)

**Allemand.** Des lettres gothiques sur papier jauni, avec une ombre sur la page. 99 % des
lettres sont justes. Il faut deux paquets de plus, voir [Livres anciens](#livres-anciens).

```bash
python3 sandwich.py -t -l frk+Fraktur -o out samples/hard/german-dark.jpg
```

En noir sur blanc :

```bash
python3 sandwich.py -t --brighten -l frk+Fraktur -o out samples/hard/german-dark.jpg
```

## Installer

Il faut Linux et un terminal. Ces commandes sont pour Debian, Ubuntu et les systèmes
de la même famille.

**1. Installez les outils dont il a besoin.** Tesseract est le programme qui
reconnaît les lettres. Les deux derniers paquets lui apprennent le français et
l'anglais.

```bash
sudo apt install git poppler-utils python3-numpy python3-pil tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng
```

**2. Téléchargez le script**, puis entrez dans son dossier.

```bash
git clone https://github.com/rcspam/sandwich-py.git
```

```bash
cd sandwich-py
```

**3. Essayez-le sur une page fournie.**

```bash
python3 sandwich.py -t -o out samples/theatre.jpg
```

Il affiche le nom des deux fichiers qu'il a créés :

```
out/theatre_ocr.pdf
out/theatre_ocr.txt
```

Ouvrez le PDF et sélectionnez quelques mots à la souris. Si ça marche, tout est prêt.

## L'utiliser sur vos pages

```bash
python3 sandwich.py -t mon-scan.pdf
```

Morceau par morceau :

- `-t` demande aussi le fichier texte. Sans lui, vous n'avez que le PDF.
- `mon-scan.pdf` est votre fichier. Ce peut être un PDF, une image (JPEG, PNG,
  TIFF...) ou un dossier entier.
- `-o out`, comme dans le premier essai, range les résultats dans le dossier `out`.
  Sans lui, ils vont à côté de votre fichier, avec `_ocr` ajouté au nom.

Le script s'attend à du français. Pour une autre langue, ajoutez son code, par
exemple `-l eng` pour l'anglais. Voir [Langues](#langues).

### À quoi ressemblent vos pages ?

La plupart du temps, il n'y a rien d'autre à faire. Les pages penchées, sombres,
couchées ou à l'envers sont remises en ordre toutes seules. Pour les autres, ajoutez
une option :

| Vos pages | Ajoutez |
|---|---|
| Deux pages de livre sur chaque scan | `--double` |
| Texte en colonnes, comme un journal ou un dictionnaire | `--columns` |
| Livres anciens avec des lettres comme `ſ` | `-l Fraktur`, voir [Livres anciens](#livres-anciens) |

| Vous voulez | Ajoutez |
|---|---|
| Papier blanc et lettres noires dans le PDF, pour des pages sombres ou jaunies | `--brighten` |
| Garder une photo telle quelle, avec la table autour | `--no-deskew` |
| Un PDF bien plus léger, en noir et blanc | `--bw` |
| Des pages qui remplissent la feuille A4 | `--fill` |
| Du papier Letter, le format des États-Unis, au lieu de l'A4 | `--paper letter` |
| Un texte sans numéros de page ni titres répétés | `--no-headers` |
| Un texte sans notes de bas de page | `--notes drop` |
| Une marque dans le texte au début de chaque page | `--page-marks` |
| Seulement certaines pages d'un PDF, ici de 10 à 25 | `--first 10 --last 25` |

Les options se combinent. Pour la liste complète, en anglais :
`python3 sandwich.py --help`

### La taille des pages

Les pages du PDF sont des feuilles A4. Votre document est au milieu de la feuille, à sa
taille réelle. S'il est plus grand que la feuille, il est réduit et le script vous le dit.
Les pages plus larges que hautes sortent en paysage.

**Pour remplir la feuille**, ajoutez `--fill`. Le document est agrandi autant que
possible, sans être déformé ni coupé.

```bash
python3 sandwich.py --fill -o out samples/theatre.jpg
```

**Pour choisir l'échelle**, ajoutez `--scale` avec un pourcentage : 100 est la taille
réelle, 80 est un peu plus petit. Si le document ne tient plus, ses bords sont coupés et
le script vous le dit.

```bash
python3 sandwich.py --scale 80 -o out samples/theatre.jpg
```

**Pour du papier Letter**, le format des États-Unis, ajoutez `--paper letter`. Il marche
aussi avec `--fill` et `--scale`.

```bash
python3 sandwich.py --paper letter --fill -o out samples/theatre.jpg
```

**Pour des pages sans feuille autour**, coupées à la taille de votre document, ajoutez
`--paper original`.

Un scan indique d'habitude sa résolution, ce qui donne la taille réelle. Une photo ne le
fait pas, donc la taille est estimée. Si elle est fausse, donnez la résolution vous-même,
par exemple `--dpi 400`.

## Exemples courants

Les pages utilisées ici sont dans le dossier `samples`. Vous pouvez coller ces
commandes telles quelles.

**Un dossier d'images, une par page, réunies en un seul livre.** Les images sont
prises dans l'ordre de leur nom, donc numérotez-les : `page-01`, `page-02`... Dix
pages prennent environ deux secondes.

```bash
python3 sandwich.py -t -o out samples/fables
```

**Un texte agréable à lire**, sans numéros de page, titres répétés ni notes. Les
phrases se suivent d'une page à l'autre.

```bash
python3 sandwich.py -t --no-headers --notes drop -o out samples/fables
```

**Un petit PDF à envoyer par mail.** Ces dix pages passent de 3,8 Mo à 0,27 Mo. Les
couleurs disparaissent, donc gardez le PDF normal pour les pages avec des photos.

```bash
python3 sandwich.py --bw -o out samples/fables
```

**Un dossier rempli de PDF.** Chacun a son propre résultat. Vous pouvez relancer la
commande plus tard : les fichiers qui finissent par `_ocr.pdf` sont ignorés.

```bash
python3 sandwich.py -t scans/
```

## Exemples difficiles

**Une page très penchée.** Celle-ci penche de 17 degrés. Elle ressort droite.

```bash
python3 sandwich.py -t -o out samples/hard/crooked.jpg
```

**La photo d'une page**, comme prise au téléphone. Gardez toute la page dans l'image, avec
un peu de table tout autour : le script trouve alors ses quatre bords, la découpe et
corrige la vue de biais. Ça marche sur une table sombre, claire ou colorée, mais pas sur
une table blanche. Ici il manque le bord du bas, donc la page est seulement redressée.

Avec `--brighten`, le PDF montre des lettres noires sur du papier blanc. Sans cette option,
le texte est aussi bon, mais le PDF garde l'aspect de la photo. Les grandes images
sombres peuvent pâlir un peu, donc évitez-la pour un livre de photographies.

```bash
python3 sandwich.py -t --brighten -o out samples/hard/photo.jpg
```

**Une image minuscule.** Elle est agrandie avant la lecture. Si vous avez encore le
livre, un nouveau scan à 300 dpi (points par pouce, un réglage de votre scanner)
donnera mieux.

```bash
python3 sandwich.py -t -l eng -o out samples/hard/small.png
```

**Deux pages de livre sur un scan.** Chaque côté est redressé séparément. Dans le
texte, la page de gauche vient d'abord, puis celle de droite.

```bash
python3 sandwich.py -t --double -o out samples/hard/two-pages.png
```

**Un dictionnaire sur trois colonnes.** Sans `--columns`, la souris peut sélectionner
les trois colonnes à la fois dans le PDF. Avec, elles restent séparées.

```bash
python3 sandwich.py -t --columns -o out samples/dictionnaire.jpg
```

**Deux pages de deux colonnes chacune.** Mettez simplement les deux options.

```bash
python3 sandwich.py -t --double --columns -o out samples/hard/two-pages-columns.jpg
```

**Le pire cas :** la page du dictionnaire couchée sur le côté, et penchée en plus. Le
texte est aussi bon qu'avant, mais il faut 13 secondes au lieu de 3 : le script
commence par lire la page dans le mauvais sens, puis s'en aperçoit. Pour un livre
entier comme celui-ci, tournez les pages avant.

```bash
python3 sandwich.py -t --columns -o out samples/hard/sideways-columns.jpg
```

**Un tableau de chiffres sur papier sombre.** Les colonnes sont alignées dans le
texte, mais vérifiez toujours les chiffres. Sur ce mauvais scan, environ un
caractère sur dix est faux.

```bash
python3 sandwich.py -t -o out samples/annuaire.jpg
```

**Un très long livre.** 300 pages ont pris 42 secondes sur un portable dont le
processeur a 20 fils d'exécution. Le script occupe une bonne partie du processeur.
Pour en garder pour vous, limitez le nombre de pages lues en même temps :

```bash
python3 sandwich.py -t -j 4 -o out samples/fables
```

## Langues

Tesseract doit connaître la langue pour bien deviner les mots. Chaque langue a un
code court et un paquet à installer :

| Langue | Option | Paquet |
|---|---|---|
| Français | rien, ou `-l fra` | `tesseract-ocr-fra` |
| Anglais | `-l eng` | `tesseract-ocr-eng` |
| Allemand | `-l deu` | `tesseract-ocr-deu` |
| Espagnol | `-l spa` | `tesseract-ocr-spa` |

Il y en a plus de cent. Si vous en demandez une que vous n'avez pas, le script
s'arrête et vous dit quoi installer. Pour une page en deux langues, réunissez les
codes : `-l fra+eng`.

### Livres anciens

Les anciens imprimeurs avaient une deuxième lettre s, le s long : `ſ`. Elle ressemble
tellement à un f que les modèles habituels se trompent, et `son` devient `fon`. Les
modèles `Fraktur` connaissent cette lettre. Dans le résultat, elle est écrite comme un
s ordinaire, pour que vous puissiez chercher les mots.

```bash
sudo apt install tesseract-ocr-frk tesseract-ocr-script-frak
```

**L'allemand en lettres gothiques (Fraktur).** Utilisez les deux modèles ensemble.
Ils lisent 98,8 % des lettres correctement sur cette page, contre 93,4 % avec
l'allemand moderne.

```bash
python3 sandwich.py -t -l frk+Fraktur -o out samples/allemand.jpg
```

**Le français imprimé avant 1800 environ.** Utilisez `Fraktur` tout seul. Ces livres
ne sont pas en lettres gothiques, mais c'est quand même lui qui les lit le mieux :

```bash
python3 sandwich.py -t -l Fraktur -o out samples/lhospital.jpg
```

| Lettres lues correctement | `fra` | `frm` | `fra+Fraktur` | `Fraktur` |
|---|---|---|---|---|
| Thevet, 1558 | 85,1 % | 81,3 % | 84,4 % | **88,5 %** |
| Bodin, 1580 | 91,9 % | 86,0 % | 92,3 % | **92,5 %** |
| L'Hospital, 1716 | 95,1 % | 93,2 % | 97,0 % | **97,9 %** |
| Rubens, 1773 | 94,3 % | 91,5 % | 95,6 % | **96,8 %** |

`frm` est le modèle du français de 1400 à 1600. Malgré son nom, il fait moins bien ici
que le français ordinaire. Pour les livres imprimés après 1800, le français ordinaire
suffit.

## Est-ce que ça lit bien ?

Aucun programme ne lit sans faute. Pour vous faire une idée, 98 % veut dire environ
une lettre fausse par ligne. Voici à quoi vous attendre :

| Page | Lettres lues correctement |
|---|---|
| Page de livre propre | 98,6 à 99,8 % |
| Photo sombre ou avec une ombre | 97,5 à 99 % |
| Livre français du XVIIIe siècle | 97 à 98 % |
| Image minuscule | 96 % |
| Dictionnaire en très petits caractères | 96 % |
| Livre français du XVIe siècle | 88 à 93 % |
| Tableau de chiffres sur papier sombre | 92 % |
| Catalogue plein de dessins et de pointillés | 84 % |

Ces chiffres viennent de passages recopiés à l'œil et comparés lettre par lettre. Il y
en a peu, surtout tirés de vieux livres français, donc les vôtres peuvent différer.

Ce que le script ne fait pas :

- lire l'écriture manuscrite et les tampons ;
- aplatir une page qui se courbe près de la reliure ;
- deviner qu'une page a des colonnes : il faut lui dire `--columns` ;
- garder le texte qu'un PDF contenait déjà : il est remplacé par le nouveau.

Les petites capitales et les chiffres romains en très petits caractères sont souvent
faux. Une carte graphique plus puissante n'y change rien, c'est le processeur qui
travaille.

## Comment ça marche

1. **Une copie de travail.** Chaque page est copiée. Sur la copie, les ombres et le
   papier jauni sont effacés, les petites lettres sont agrandies et les traits des
   tableaux sont gommés. La page que vous verrez dans le PDF n'est retouchée
   que si vous le demandez, avec `--brighten` ou `--bw`.
2. **Le redressement.** Sur une photo, la page est d'abord découpée et remise en
   rectangle. Puis le script essaie de petites rotations jusqu'à ce que les lignes de
   texte soient droites, et tourne la copie et votre page.
3. **La lecture.** Tesseract lit la copie et dit à quel point il est sûr de chaque mot.
   S'il n'est pas sûr, le script regarde si la page est couchée, ou réessaie avec
   d'autres réglages, et garde la meilleure lecture. Les lettres et
   factures sur papier bien blanc sont lues deux fois : sur la copie, et sur votre page
   telle quelle.
4. **Le PDF.** Votre page y entre comme une image, et les mots sont placés derrière,
   invisibles, chacun à sa place. C'est le « sandwich ».
5. **Le fichier texte.** La position de chaque mot indique où commencent les
   paragraphes, de combien les vers sont en retrait et où sont les colonnes d'un
   tableau.

Les détails, les mesures et les idées qui n'ont pas marché sont dans
[docs/how-it-works.md](docs/how-it-works.md), en anglais.

## D'où ça vient

L'idée et le nom viennent de [pdfsandwich](http://www.tobias-elze.de/pdfsandwich/), de
Tobias Elze. Le code, lui, est nouveau. Je voulais des fichiers texte qui gardent la
disposition de la page, et un outil qui reste petit et rapide.
[OCRmyPDF](https://github.com/ocrmypdf/OCRmyPDF) est un programme plus gros et plus
complet pour faire des PDF où l'on peut chercher. Regardez-le si vous n'avez pas besoin
du texte mis en page.

## Pour les développeurs

Un seul fichier Python, `sandwich.py`, testé avec Python 3.12, Tesseract 5.3.4 et
Poppler 24.02. Deux programmes facultatifs : `unpaper` pour l'option `--clean`, et
`jbig2` pour des PDF en noir et blanc plus légers.

Les tests dessinent leurs propres pages, puis vérifient que le script les relit bien. Il
leur faut pour ça le modèle anglais et la police DejaVu (`fonts-dejavu-core`, déjà
présente sur la plupart des systèmes). Le script lui-même n'utilise pas cette police.

```bash
python3 -m unittest discover -s tests
```

Pour mesurer un résultat par rapport à un passage que vous avez recopié :

```bash
python3 tests/score.py tests/references/lhospital.txt out/lhospital_ocr.txt
```

## Licence

GPL 3, voir [LICENSE](LICENSE). Les pages de `samples` sont dans le domaine public,
leurs sources sont dans [samples/README.md](samples/README.md). Le script contient la
police vide de 572 octets que Tesseract utilise dans ses propres PDF (`pdf.ttf`,
Apache 2.0).
