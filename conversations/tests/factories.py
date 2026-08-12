import factory
from django.contrib.auth.models import User
from django.utils import timezone

from conversations.models import Conversation, ConversationMessage, UserProfile


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User

    username = factory.Sequence(lambda n: f"agent{n}")


class UserProfileFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = UserProfile

    user = factory.SubFactory(UserFactory)
    role = UserProfile.ROLE_AGENT


class ConversationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Conversation

    customer_id = factory.Sequence(lambda n: f"cust-{n}")
    agent = factory.SubFactory(UserFactory)


class ConversationMessageFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ConversationMessage

    conversation = factory.SubFactory(ConversationFactory)
    sender = ConversationMessage.SENDER_CUSTOMER
    text = "I can't access my account."
    sent_at = factory.LazyFunction(timezone.now)


def agent_with_profile(role=UserProfile.ROLE_AGENT):
    user = UserFactory()
    UserProfileFactory(user=user, role=role)
    return user
