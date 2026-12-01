from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

UserModel = get_user_model()


class CaseInsensitiveModelBackend(ModelBackend):
    """
    Loginni katta-kichik harfga qaramasdan tekshiradi: "Jasmina", "jasmina"
    va "JASMINA" — bitta foydalanuvchi. Parol esa aynan yozilganidek tekshiriladi.

    Loginlar ham katta-kichik harfdan qat'i nazar noyob (formalar shuni
    tekshiradi). Eski ma'lumotda bir xil loginning ikki xil yozilishi bo'lsa,
    aynan mos kelgani tanlanadi.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(UserModel.USERNAME_FIELD)
        if username is None or password is None:
            return None
        username = username.strip()

        lookup = {f"{UserModel.USERNAME_FIELD}__iexact": username}
        candidates = list(UserModel._default_manager.filter(**lookup)[:5])
        user = None
        if len(candidates) == 1:
            user = candidates[0]
        else:
            user = next((u for u in candidates if u.get_username() == username), None)

        if user is None:
            # Foydalanuvchi bor-yo'qligini javob vaqtidan bilib bo'lmasin
            UserModel().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
