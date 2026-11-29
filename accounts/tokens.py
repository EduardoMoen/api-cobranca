from rest_framework_simplejwt.tokens import RefreshToken


class CustomRefreshToken(RefreshToken):
    @classmethod
    def for_user(cls, user):
        token = super().for_user(user)

        token["username"] = user.username

        # First name do cadastro (admin do Django); só vai se estiver preenchido
        nome = (user.first_name or "").strip()
        if nome:
            token["nome"] = nome

        if user.escritorio:
            token["escritorio_id"] = str(user.escritorio_id)
            token["nome_escritorio"] = user.escritorio.nome

        return token
