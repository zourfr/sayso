"""Quick actions in one more language: a whole sentence that is clear becomes the English one, and from there on every rule and check is the same.

Whatever does not fit completely stays as it is, and a model reads it: those know every language.
"""
from __future__ import annotations

import re
import unicodedata

NAMES = {"es": "Spanish", "fr": "French", "de": "German", "vi": "Vietnamese"}

# {x} is a name or text, {y} the text of a message, {n} a number, {t} a time of the day. All without accents: people leave them out too.
_SAID = {
    "es": {
        "open {x}": "(?:abre|abrir|abreme|inicia|lanza) (?:el |la |los )?{x}", "close {x}": "(?:cierra|cerrar) (?:el |la )?{x}", "minimize {x}": "minimiza(?:r)? (?:el |la )?{x}", "maximize {x}": "maximiza(?:r)? (?:el |la )?{x}",
        "switch to {x}": "(?:cambia|cambiar|ve|vuelve) al? {x}", "volume {n}": "(?:pon |sube |baja )?(?:el )?volumen (?:al?|en) {n}(?: ?%| por ciento)?", "volume up": "(?:sube|subir) (?:el )?volumen|mas alto", "volume down": "(?:baja|bajar) (?:el )?volumen|mas bajo",
        "mute": "(?:silencia|silencio|quita el sonido)(?: (?:el )?(?:sonido|volumen|pc|ordenador))?", "unmute": "(?:activa|pon) el sonido", "brightness {n}": "(?:pon |sube |baja )?(?:el )?brillo (?:al?|en) {n}(?: ?%| por ciento)?",
        "brightness up": "(?:sube|subir) (?:el )?brillo", "brightness down": "(?:baja|bajar) (?:el )?brillo", "turn on dark mode": "(?:activa|pon) (?:el )?modo oscuro", "turn on light mode": "(?:activa|pon) (?:el )?modo claro|(?:desactiva|quita) (?:el )?modo oscuro",
        "take a screenshot": "(?:haz|toma|saca) (?:una )?captura(?: de pantalla)?|captura de pantalla", "lock the pc": "bloquea (?:el |la |mi )?(?:pc|ordenador|computadora|pantalla)", "shut down the pc": "apaga (?:el |la |mi )?(?:pc|ordenador|computadora)",
        "restart the pc": "reinicia (?:el |la |mi )?(?:pc|ordenador|computadora)", "pause the music": "(?:pausa|para|deten) (?:la )?(?:musica|cancion)", "next song": "(?:siguiente|proxima) cancion|pasa la cancion", "previous song": "cancion anterior",
        "set a timer for {n} minutes": "(?:pon|crea|inicia) (?:un )?temporizador (?:de|para) {n} minutos?", "remind me in {n} minutes to {y}": "recuerdame (?:en|dentro de) {n} minutos? (?:que |de |a )?{y}", "remind me at {t} to {y}": "recuerdame a las? {t} (?:que |de |a )?{y}",
        "search youtube for {x}": "busca(?:r)? {x} en youtube", "search for {x}": "busca(?:r)? {x}(?: en (?:google|internet))?", "what time is it": "que hora es", "what day is it": "que (?:dia|fecha) es(?: hoy)?", "weather in {x}": "(?:que |el )?tiempo (?:hace )?en {x}|clima en {x2}",
        "scroll down": "(?:baja|desplazate hacia abajo)(?: la pagina)?", "scroll up": "(?:sube|desplazate hacia arriba)(?: la pagina)?", "new tab": "(?:abre (?:una )?)?(?:nueva pestana|pestana nueva)", "close this tab": "cierra (?:la|esta) pestana", "go back": "(?:vuelve |ve )?atras",
        "refresh the page": "(?:actualiza|recarga) (?:la )?pagina", "copy this": "copia (?:esto|eso)|copialo", "paste it": "pega(?: (?:esto|eso))?|pegalo", "select all": "selecciona(?:r)? todo", "show the desktop": "(?:muestra|ensename|ve a) (?:el )?escritorio",
        "turn on wifi": "(?:activa|enciende) (?:el )?wi-?fi", "turn off wifi": "(?:desactiva|apaga) (?:el )?wi-?fi", "turn on bluetooth": "(?:activa|enciende) (?:el )?bluetooth", "turn off bluetooth": "(?:desactiva|apaga) (?:el )?bluetooth",
        "open downloads folder": "abre (?:la carpeta de |las |mis )?descargas", "click {x}": "(?:haz )?clic en {x}|pulsa (?:en )?{x2}", "message {x}: {y}": "(?:escribe|manda un mensaje|envia un mensaje) a {x} ?: ?{y}", "how much battery is left": "cuanta bateria (?:queda|tengo)"},
    "fr": {
        "open {x}": "(?:ouvre|ouvrir|lance|demarre) (?:le |la |l'|les )?{x}", "close {x}": "(?:ferme|fermer) (?:le |la |l')?{x}", "minimize {x}": "(?:minimise|reduis|reduire) (?:le |la |l')?{x}", "maximize {x}": "(?:maximise|agrandis) (?:le |la |l')?{x}",
        "switch to {x}": "(?:passe|va|retourne) (?:a|sur) {x}", "volume {n}": "(?:mets |monte |baisse )?(?:le )?(?:volume|son) a {n}(?: ?%| pour ?cent)?", "volume up": "(?:monte|augmente) (?:le )?(?:volume|son)|plus fort", "volume down": "(?:baisse|diminue) (?:le )?(?:volume|son)|moins fort",
        "mute": "coupe (?:le )?(?:son|volume)|muet", "unmute": "(?:remets|active|retablis) le son", "brightness {n}": "(?:mets |monte |baisse )?(?:la )?luminosite a {n}(?: ?%| pour ?cent)?",
        "brightness up": "(?:monte|augmente) (?:la )?luminosite", "brightness down": "(?:baisse|diminue) (?:la )?luminosite", "turn on dark mode": "(?:active|mets) (?:le )?mode sombre", "turn on light mode": "(?:active|mets) (?:le )?mode clair|desactive (?:le )?mode sombre",
        "take a screenshot": "(?:fais|prends) (?:une )?capture(?: d'ecran)?|capture d'ecran", "lock the pc": "verrouille (?:le |la |l'|mon |l')?(?:pc|ordinateur|ecran)", "shut down the pc": "(?:eteins|arrete) (?:le |l'|mon )?(?:pc|ordinateur)",
        "restart the pc": "redemarre (?:le |l'|mon )?(?:pc|ordinateur)", "pause the music": "(?:mets (?:la )?musique en pause|(?:pause|arrete|coupe) (?:la )?musique)", "next song": "(?:chanson|musique|piste) suivante", "previous song": "(?:chanson|musique|piste) precedente",
        "set a timer for {n} minutes": "(?:mets|lance|cree|regle) (?:un )?minuteur (?:de|pour|sur) {n} minutes?", "remind me in {n} minutes to {y}": "rappelle[- ]moi dans {n} minutes? (?:de |d'|que )?{y}", "remind me at {t} to {y}": "rappelle[- ]moi a {t} (?:de |d'|que )?{y}",
        "search youtube for {x}": "(?:cherche|recherche) {x} sur youtube", "search for {x}": "(?:cherche|recherche) {x}(?: sur (?:google|internet))?", "what time is it": "quelle heure (?:est[- ]il|il est)|il est quelle heure", "what day is it": "(?:quel jour|quelle date) (?:sommes[- ]nous|on est|est[- ]on)|on est quel jour", "weather in {x}": "(?:quel temps (?:fait[- ]il )?|(?:la )?meteo )a {x}",
        "scroll down": "(?:descends|defile vers le bas)(?: la page)?", "scroll up": "(?:remonte|defile vers le haut)(?: la page)?", "new tab": "(?:ouvre (?:un )?)?nouvel onglet", "close this tab": "ferme (?:l'|cet )onglet", "go back": "(?:retour|reviens)(?: en arriere)?|page precedente",
        "refresh the page": "(?:actualise|recharge|rafraichis) (?:la )?page", "copy this": "copie(?: (?:ca|ceci|cela))?", "paste it": "colle(?: (?:ca|ceci))?", "select all": "(?:selectionne|tout) (?:tout|selectionner)", "show the desktop": "(?:affiche|montre) (?:le |moi le )?bureau",
        "turn on wifi": "(?:active|allume) (?:le )?wi-?fi", "turn off wifi": "(?:desactive|coupe|eteins) (?:le )?wi-?fi", "turn on bluetooth": "(?:active|allume) (?:le )?bluetooth", "turn off bluetooth": "(?:desactive|coupe|eteins) (?:le )?bluetooth",
        "open downloads folder": "ouvre (?:le dossier (?:des )?|les |mes )?telechargements", "click {x}": "clique sur {x}|appuie sur {x2}", "message {x}: {y}": "(?:ecris|envoie un message) a {x} ?: ?{y}", "how much battery is left": "(?:combien de batterie (?:reste[- ]t[- ]il|il reste|me reste[- ]t[- ]il)|il reste combien de batterie)"},
    "de": {
        "turn on wifi": "(?:schalte|mach) (?:das )?w(?:i-?fi|lan) (?:ein|an)|w(?:i-?fi|lan) (?:ein|an)", "turn off wifi": "(?:schalte|mach) (?:das )?w(?:i-?fi|lan) aus|w(?:i-?fi|lan) aus", "turn on bluetooth": "(?:schalte |mach )?bluetooth (?:ein|an)", "turn off bluetooth": "(?:schalte |mach )?bluetooth aus",
        "open downloads folder": "offne (?:den ordner |die |meine |den )?downloads?(?:[- ]?ordner)?", "new tab": "(?:offne )?(?:einen )?neuen? tab", "close this tab": "schlie(?:ß|ss)e? (?:den|diesen) tab", "take a screenshot": "(?:mach|erstelle?|nimm) (?:einen? )?(?:screenshot|bildschirmfoto)(?: auf)?|screenshot|bildschirmfoto",
        "open {x}": "(?:offne|starte?) (?:mal |bitte )?(?:den |die |das )?{x}|mach {x2} auf", "close {x}": "(?:schlie(?:ß|ss)e?|beende) (?:den |die |das )?{x}|mach {x2} zu", "minimize {x}": "minimiere? (?:den |die |das )?{x}", "maximize {x}": "maximiere? (?:den |die |das )?{x}",
        "switch to {x}": "(?:wechsle?|geh) zu {x}", "volume {n}": "(?:(?:stelle?|mach|setze?) )?(?:die )?lautstarke auf {n}(?: ?%| prozent)?", "volume up": "(?:mach (?:es )?|dreh )?lauter|lautstarke (?:hoch|erhohen)", "volume down": "(?:mach (?:es )?|dreh )?leiser|lautstarke (?:runter|verringern)",
        "mute": "(?:ton|sound) aus|stumm(?:schalten)?|(?:schalte|mach) (?:den ton|den sound) (?:aus|stumm)", "unmute": "(?:ton|sound) (?:an|ein)|(?:schalte|mach) (?:den ton|den sound) (?:an|ein)", "brightness {n}": "(?:(?:stelle?|mach|setze?) )?(?:die )?helligkeit auf {n}(?: ?%| prozent)?",
        "brightness up": "(?:mach (?:den bildschirm )?)?heller|helligkeit (?:hoch|erhohen)", "brightness down": "(?:mach (?:den bildschirm )?)?dunkler|helligkeit (?:runter|verringern)", "turn on dark mode": "(?:schalte |mach )?(?:den )?(?:dunkelmodus|dunklen modus|dark mode) (?:an|ein)", "turn on light mode": "(?:schalte |mach )?(?:den )?(?:hellen modus|hellmodus) (?:an|ein)|(?:schalte |mach )?(?:den )?(?:dunkelmodus|dunklen modus|dark mode) aus",
        "lock the pc": "sperre? (?:den |meinen )?(?:pc|computer|rechner|bildschirm)", "shut down the pc": "(?:fahre?|schalte?) (?:den |meinen )?(?:pc|computer|rechner) (?:herunter|runter|aus)", "restart the pc": "(?:starte?) (?:den |meinen )?(?:pc|computer|rechner) neu",
        "pause the music": "(?:pausiere?|stoppe?) (?:die )?musik|musik (?:pausieren|aus|anhalten)", "next song": "nachste[rsn]? (?:lied|song|titel)", "previous song": "(?:vorheriges|letztes) lied|(?:vorheriger|letzter) (?:song|titel)",
        "set a timer for {n} minutes": "(?:stelle?|starte?|mach) (?:einen )?timer (?:auf|fur|von) {n} minuten?", "remind me in {n} minutes to {y}": "erinnere? mich in {n} minuten? (?:daran, |an )?{y}", "remind me at {t} to {y}": "erinnere? mich um {t} (?:daran, |an )?{y}",
        "search youtube for {x}": "suche? (?:auf|bei|in) youtube nach {x}|suche? (?:nach )?{x2} (?:auf|bei) youtube", "search for {x}": "suche? (?:(?:im internet|bei google|auf google) )?nach {x}|google {x2}", "what time is it": "wie spat ist es|wie viel uhr ist es", "what day is it": "welcher tag ist (?:heute|es)|welches datum (?:ist|haben wir)(?: heute)?",
        "weather in {x}": "(?:wie (?:ist|wird) )?das wetter in {x}|wetter in {x2}", "scroll down": "(?:scrolle?|geh) (?:nach unten|runter)", "scroll up": "(?:scrolle?|geh) (?:nach oben|hoch)", "go back": "(?:geh )?zuruck", "refresh the page": "(?:lade? (?:die )?seite neu|aktualisiere? (?:die )?seite)",
        "copy this": "kopiere?(?: (?:das|dies|es))?", "paste it": "(?:fuge? (?:das|es) )?ein(?:fugen)?", "select all": "(?:wahle? alles aus|alles (?:auswahlen|markieren)|markiere? alles)", "show the desktop": "(?:zeige?|geh zum) (?:mir )?(?:den )?desktop",
        "click {x}": "(?:klicke?|druck(?:e)?|tippe?) auf {x}", "message {x}: {y}": "(?:schreibe?(?: an)?|schicke?(?: eine)? nachricht an) {x} ?: ?{y}", "how much battery is left": "wie viel akku (?:habe ich|ist)(?: noch)?(?: ubrig)?"},
    "vi": {
        "turn on wifi": "bat wi-?fi(?: len)?", "turn off wifi": "tat wi-?fi(?: di)?", "turn on bluetooth": "bat bluetooth(?: len)?", "turn off bluetooth": "tat bluetooth(?: di)?", "open downloads folder": "mo (?:thu muc )?(?:tai xuong|tai ve|downloads?)",
        "new tab": "(?:mo )?(?:the|tab) moi", "close this tab": "(?:dong|tat) (?:the|tab)(?: nay)?", "take a screenshot": "chup (?:anh )?man hinh", "lock the pc": "khoa (?:may|may tinh|man hinh)(?: lai)?", "shut down the pc": "tat may(?: tinh)?(?: di)?", "restart the pc": "khoi dong lai(?: may(?: tinh)?)?",
        "volume {n}": "(?:(?:chinh|de|tang|giam|cho) )?am luong (?:len |xuong |ve |o )?(?:muc )?{n}(?: ?%| phan tram)?", "volume up": "tang (?:am luong|tieng)(?: len)?|to hon|to len", "volume down": "giam (?:am luong|tieng)(?: xuong)?|nho lai|nho hon", "mute": "tat (?:tieng|am thanh|am)(?: di)?", "unmute": "(?:bat|mo) (?:tieng|am thanh)(?: len)?",
        "brightness {n}": "(?:(?:chinh|de|tang|giam|cho) )?do sang (?:man hinh )?(?:len |xuong |ve |o )?(?:muc )?{n}(?: ?%| phan tram)?", "brightness up": "tang do sang(?: man hinh)?(?: len)?|sang hon", "brightness down": "giam do sang(?: man hinh)?(?: xuong)?|toi hon",
        "turn on dark mode": "bat (?:che do )?(?:toi|ban dem)", "turn on light mode": "bat (?:che do )?sang|tat che do (?:toi|ban dem)", "pause the music": "(?:dung|tam dung|tat) (?:bai hat|nhac)(?: lai| di)?", "next song": "(?:chuyen )?bai (?:tiep(?: theo)?|ke tiep)|(?:chuyen|qua) bai", "previous song": "bai truoc(?: do)?",
        "set a timer for {n} minutes": "(?:dat |hen )?(?:hen gio|dem nguoc|gio) {n} phut", "remind me in {n} minutes to {y}": "nhac (?:toi|minh|tao|em|anh) (?:sau |trong )?{n} phut (?:nua )?{y}|{n2} phut nua nhac (?:toi|minh|tao|em|anh) {y2}", "remind me at {t} to {y}": "nhac (?:toi|minh|tao|em|anh) (?:luc|vao luc|vao) {t} {y}|(?:luc )?{t2} nhac (?:toi|minh|tao|em|anh) {y2}",
        "search youtube for {x}": "tim(?: kiem)? {x} (?:tren|o) youtube|(?:tren )?youtube tim {x2}", "search for {x}": "(?:tim(?: kiem)?|tra) {x}(?: tren (?:google|mang))?", "what time is it": "(?:bay gio la )?may gio(?: roi)?|bay gio la may gio(?: roi)?", "what day is it": "hom nay (?:la )?(?:ngay may|ngay bao nhieu|thu may)",
        "weather in {x}": "thoi tiet (?:o |tai )?{x}", "scroll down": "(?:cuon|keo|luot) xuong", "scroll up": "(?:cuon|keo|luot) len", "go back": "(?:quay lai|tro lai|lui lai)", "refresh the page": "(?:tai lai|lam moi)(?: trang)?", "copy this": "(?:sao chep|copy)(?: (?:cai nay|no))?", "paste it": "dan(?: (?:vao|vao day|no))?",
        "select all": "chon (?:tat ca|het)", "show the desktop": "(?:hien|ve|ra) (?:man hinh chinh|desktop)", "message {x}: {y}": "nhan(?: tin)?(?: cho)? {x} ?: ?{y}", "click {x}": "(?:bam|nhan|click|nhap)(?: vao| chuot vao)? (?:nut )?{x}", "how much battery is left": "(?:con bao nhieu pin|pin con (?:bao nhieu|may phan tram))(?: vay)?",
        "switch to {x}": "chuyen (?:sang|qua|den) {x}", "minimize {x}": "thu nho {x}", "maximize {x}": "phong to {x}", "open {x}": "(?:mo|bat|khoi dong)(?: ung dung| app)? {x}(?: len)?", "close {x}": "(?:dong|tat|thoat)(?: ung dung| app)? {x}(?: lai| di)?"},
}
_POLITE = {"es": r"(?:(?:por favor|oye|puedes|podrias|quiero que)[ ,]+)*", "fr": r"(?:(?:s'il te plait|s'il vous plait|stp|peux[- ]tu|tu peux|est-ce que tu peux)[ ,]+)*", "de": r"(?:(?:bitte|kannst du|konntest du|hey)[ ,]+)*", "vi": r"(?:(?:hay|lam on|giup (?:toi|minh)|ban oi|oi|vui long|(?:ban )?co the)[ ,]+)*"}
_AFTER = {"es": r"(?:[ ,]+(?:por favor|ahora|gracias))*", "fr": r"(?:[ ,]+(?:s'il te plait|s'il vous plait|stp|maintenant|merci))*", "de": r"(?:[ ,]+(?:bitte|jetzt|danke|mal))*", "vi": r"(?:[ ,]+(?:giup (?:toi|minh)|di|nhe|nha|voi|ngay|cam on))*"}
_AND = {"es": r"\s*,?\s+(?:y luego|y despues|y|e|luego|despues)\s+|\s*[,;]\s+", "fr": r"\s*,?\s+(?:et puis|et ensuite|et|puis|ensuite)\s+|\s*[,;]\s+", "de": r"\s*,?\s+(?:und dann|und danach|und|dann|danach)\s+|\s*[,;]\s+", "vi": r"\s*,?\s+(?:va sau do|va roi|roi sau do|sau do|va|roi)\s+|\s*[,;]\s+"}
_NUMBERS = {"es": "un uno una:1 dos:2 tres:3 cuatro:4 cinco:5 seis:6 siete:7 ocho:8 nueve:9 diez:10 quince:15 veinte:20 treinta:30 cincuenta:50 cien:100", "fr": "un une:1 deux:2 trois:3 quatre:4 cinq:5 six:6 sept:7 huit:8 neuf:9 dix:10 quinze:15 vingt:20 trente:30 cinquante:50 cent:100",
            "de": "ein eine einer:1 zwei:2 drei:3 vier:4 funf:5 sechs:6 sieben:7 acht:8 neun:9 zehn:10 funfzehn:15 zwanzig:20 dreißig dreissig:30 funfzig:50 hundert:100", "vi": "mot:1 hai:2 ba:3 bon:4 nam:5 sau:6 bay:7 tam:8 chin:9 muoi:10"}
_PART = {"es": (r"de la manana|am", r"de la tarde|de la noche|pm"), "fr": (r"du matin", r"de l'apres-midi|du soir"), "de": (r"(?:am )?morgens?", r"(?:am )?(?:nachmittags?|abends?)"), "vi": (r"sang", r"chieu|toi")}


def _plain(text: str) -> str:
    """Lower case and without accents, with every letter at its old place."""
    return "".join("d" if c in "đĐ" else unicodedata.normalize("NFD", c)[0].lower() for c in text)


def _number(lang: str) -> dict[str, str]:
    return {w: n for group in re.findall(r"([^:]+):(\d+)\s*", _NUMBERS[lang]) for w in group[0].split() for n in (group[1],)}


def _compiled(lang: str) -> list[tuple[str, re.Pattern]]:
    numbers = r"\d{1,3}|" + "|".join(sorted(_number(lang), key=len, reverse=True))
    am, pm = _PART[lang]
    time = rf"\d{{1,2}}(?:\s*(?::|\.|h|uhr|gio)\s*(?:\d\d)?)?(?:\s*(?:{am}|{pm}))?"
    kinds = {"x": r".{1,120}?", "y": r".{1,1500}?", "n": numbers, "t": time}
    return [(to, re.compile(_POLITE[lang] + "(?:" + re.sub(r"\{([xynt])(2?)\}", lambda m: f"(?P<{m[1]}{m[2]}>{kinds[m[1]]})", form).replace(" ", r"\s+").replace(r"\s+?", r"\s*") + ")" + _AFTER[lang] + r"[\s.!?¿¡]*"))
            for to, form in sorted(_SAID[lang].items(), key=lambda f: f[0] in ("open {x}", "close {x}"))]  # "close this tab" is no app


_ready: dict[str, list] = {}
_OF_THE_PC = {"descargas": "downloads", "telechargements": "downloads", "ajustes": "settings", "configuracion": "settings", "parametres": "settings", "reglages": "settings", "einstellungen": "settings", "cai dat": "settings",
              "calculadora": "calculator", "calculatrice": "calculator", "taschenrechner": "calculator", "may tinh": "calculator", "bloc de notas": "notepad", "bloc-notes": "notepad", "bloc notes": "notepad", "explorador de archivos": "file explorer",
              "explorateur de fichiers": "file explorer", "datei-explorer": "file explorer", "camara": "camera", "kamera": "camera", "todo": "everything", "tout": "everything", "alles": "everything", "tat ca": "everything",
              "esta ventana": "this window", "la ventana": "this window", "cette fenetre": "this window", "la fenetre": "this window", "dieses fenster": "this window", "das fenster": "this window", "cua so nay": "this window"}


def _time(said: str, lang: str) -> str:
    hour, *more = re.findall(r"\d+", said)
    minute = more[0] if more else "00"
    am, pm = _PART[lang]
    if re.search(rf"(?:{pm})$", said) and int(hour) < 12:
        return f"{int(hour) + 12}:{minute}"
    if re.search(rf"(?:{am})$", said):
        return f"{int(hour) % 12:02}:{minute}"
    return f"{hour}:{minute}" if more or int(hour) > 12 else hour


def _one(text: str, lang: str) -> str:
    said = _plain(text)
    for to, form in _ready.setdefault(lang, _compiled(lang)):
        if not (m := form.fullmatch(said)):
            continue

        def filled(slot: re.Match) -> str:
            name = next((g for g in (slot[1], slot[1] + "2") if m.groupdict().get(g)), slot[1])
            words = text[slice(*m.span(name))].strip()
            if slot[1] == "n":
                return _number(lang).get(m[name], m[name])
            if slot[1] == "t":
                return _time(m[name], lang)
            return _OF_THE_PC.get(m[name].strip(), words) if slot[1] == "x" else words
        return re.sub(r"\{([xynt])\}", filled, to)
    return ""


def english(text: str, lang: str) -> str:
    """The English sentence for these words, "" when one part of them is not clear."""
    text = unicodedata.normalize("NFC", " ".join(text.replace("’", "'").split())).lstrip("¿¡ ")
    if lang not in _SAID or not text or len(text) > 300:
        return ""
    whole = _one(text, lang)
    if re.search(r'["“”:]', text):  # the user's own words are never taken apart
        return whole
    bits, at = [], 0
    for m in re.finditer(_AND[lang], _plain(text)):
        bits.append(text[at:m.start()])
        at = m.end()
    parts = [_one(b, lang) for b in [*bits, text[at:]]]
    if len(parts) > 1 and all(parts):
        return " and ".join(parts)
    return "" if len(parts) > 1 and re.match(r"(?:open|close|switch to|click|minimize|maximize) ", whole) else whole  # no app is called "Brave and write a poem"
