## Interface minimale partagée lot 1 / lot 3 (métadonnées de projet, v0, à ne pas élargir)
Frontmatter de la note Obsidian du projet. Source de vérité : la note (LiveSync). Aucun registre parallèle.
- harness_id : UUID v4, écrit une seule fois, immuable (identité stable). Propriétaire : lot 3.
- harness_niveau : light | standard | advanced. Sens défini par lot 1.
- harness_risques : liste d'identifiants de modules de risque, indépendants les uns des autres. Lot 1.
- harness_techno : identifiant libre (ex. nextjs, python-api, autre:NOM) ou vide. Jamais de valeur par défaut imposée. Lot 1.
- harness_mobile : aucun | responsive | pwa | natif | a-qualifier. Lot 1.
- harness_incubation : true | false. Lot 1.
- harness_racine : chemin relatif de la racine liée. INFORMATIF seulement, jamais une autorisation.
Règles : les clés inconnues sont conservées telles quelles. Aucune métadonnée éditable n'étend un droit : les droits viennent d'une autorité hors de la note (lot 3). Les deux lots ne sont jamais sur la même branche : aucune dépendance de code entre eux, seulement ce contrat.
