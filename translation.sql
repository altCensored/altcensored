-- Menu labels the site needs; ytac init creates the table but leaves it empty.
-- The column 'se' holds Swedish.
INSERT INTO translation (varname, en, de, es, fr, pt, nl, it, se) VALUES
    ('navtab1', 'video', 'video', 'vídeo', 'vidéo', 'vídeo', 'video', 'video', 'video'),
    ('navtab2', 'channel', 'kanal', 'canal', 'canal', 'canal', 'kanaal', 'canale', 'kanal'),
    ('navtab3', 'playlist', 'playlist', 'playlist', 'playlist', 'playlist', 'afspeellijst', 'playlist', 'spellista'),
    ('navtab4', 'category', 'kategorie', 'categoría', 'catégorie', 'categoria', 'categorie', 'categoria', 'kategori'),
    ('navtab5', 'settings', 'einstellungen', 'ajustes', 'paramètres', 'configurações', 'instellingen', 'impostazioni', 'inställningar'),
    ('navtab6', 'user', 'benutzer', 'usuario', 'usager', 'usuário', 'gebruiker', 'utente', 'användare')
ON CONFLICT DO NOTHING;
