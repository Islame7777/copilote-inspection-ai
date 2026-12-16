from types import SimpleNamespace

import pytest

from app import voice


def fichier_audio(tmp_path, nom="note.wav", contenu=b"mocked-audio-input"):
    chemin = tmp_path / nom
    chemin.write_bytes(contenu)
    return chemin


class FauxWhisper:
    def __init__(self, segments, info=None, erreur=None):
        self.segments = segments
        self.info = info or SimpleNamespace(
            language="fr", language_probability=0.98, duration=1.25
        )
        self.erreur = erreur

    def transcribe(self, chemin, **kwargs):
        if self.erreur:
            raise self.erreur
        assert kwargs["language"] == "fr"
        return iter(self.segments), self.info


def segment(texte=" Rayure près de la soudure. ", **mesures):
    metriques = {"avg_logprob": -0.1, "no_speech_prob": 0.01,
                 "compression_ratio": 1.1, **mesures}
    return SimpleNamespace(start=0.0, end=1.0, text=texte, **metriques)


def test_transcrire_audio_valide_retourne_texte_segments_et_confiance(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "_charger_modele", lambda _nom: FauxWhisper([segment()]))
    monkeypatch.setattr(voice, "charger_lexique", lambda: {"termes": [], "corrections": {}})

    resultat = voice.transcrire(fichier_audio(tmp_path), utiliser_lexique=False)

    assert resultat["texte"] == "Rayure près de la soudure."
    assert resultat["statut"] == "ok"
    assert resultat["langue"] == "fr"
    assert resultat["segments"][0]["avg_logprob"] == -0.1
    assert resultat["confiance"]["probabilite_langue"] == 0.98


def test_fichier_audio_vide_refuse_avant_chargement_modele(tmp_path, monkeypatch):
    monkeypatch.setattr(
        voice, "_charger_modele",
        lambda _nom: pytest.fail("Le modèle ne doit pas être chargé pour un fichier vide"),
    )

    with pytest.raises(voice.AudioInvalide, match="vide"):
        voice.transcrire(fichier_audio(tmp_path, contenu=b""))


def test_audio_corrompu_est_signale_comme_invalide(tmp_path, monkeypatch):
    monkeypatch.setattr(
        voice, "_charger_modele",
        lambda _nom: FauxWhisper([], erreur=RuntimeError("conteneur audio invalide")),
    )

    with pytest.raises(voice.AudioInvalide, match="Audio illisible"):
        voice.transcrire(fichier_audio(tmp_path), utiliser_lexique=False)


def test_transcription_vide_est_signalee(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "_charger_modele", lambda _nom: FauxWhisper([]))

    resultat = voice.transcrire(fichier_audio(tmp_path), utiliser_lexique=False)

    assert resultat["texte"] == ""
    assert resultat["statut"] == "vide"
    assert resultat["incertitudes"] == ["transcription_vide"]


def test_segment_peu_fiable_est_signale(tmp_path, monkeypatch):
    segment_incertain = segment(avg_logprob=-1.5, no_speech_prob=0.8)
    monkeypatch.setattr(
        voice, "_charger_modele", lambda _nom: FauxWhisper([segment_incertain])
    )

    resultat = voice.transcrire(fichier_audio(tmp_path), utiliser_lexique=False)

    assert resultat["statut"] == "incertain"
    assert "probabilite_silence_elevee" in resultat["incertitudes"]
    assert "confiance_segment_faible" in resultat["incertitudes"]


def test_erreur_chargement_modele_est_propagee_sans_transcription(tmp_path, monkeypatch):
    def modele_indisponible(_nom):
        raise voice.VoixIndisponible("bundle local absent")

    monkeypatch.setattr(voice, "_charger_modele", modele_indisponible)

    with pytest.raises(voice.VoixIndisponible, match="bundle local absent"):
        voice.transcrire(fichier_audio(tmp_path), utiliser_lexique=False)


def test_modele_local_absent_est_detecte_sans_telechargement(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "WHISPER_DIR", str(tmp_path))

    with pytest.raises(voice.VoixIndisponible, match="Aucun téléchargement automatique"):
        voice._resoudre_modele_local("small")


def test_bundle_local_complet_est_resolu(tmp_path, monkeypatch):
    dossier_modele = tmp_path / "small"
    dossier_modele.mkdir()
    for nom in voice.FICHIERS_MODELE_REQUIS:
        (dossier_modele / nom).touch()
    monkeypatch.setattr(voice, "WHISPER_DIR", str(tmp_path))

    assert voice._resoudre_modele_local("small") == dossier_modele.resolve()


def test_extension_audio_non_prise_en_charge(tmp_path, monkeypatch):
    monkeypatch.setattr(
        voice, "_charger_modele",
        lambda _nom: pytest.fail("Le modèle ne doit pas être chargé pour un format interdit"),
    )

    with pytest.raises(voice.AudioInvalide, match="Format audio non pris en charge"):
        voice.transcrire(fichier_audio(tmp_path, "note.exe"))
