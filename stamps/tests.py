from datetime import timedelta
import re
import time
from django.contrib.staticfiles import finders
from django.urls import reverse
from unittest.mock import patch
from allauth.account.models import EmailAddress
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from .models import Stamp, StampParticipation
from .views import email_verified

#uses temporary email storage during tests
@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class AuthTests(TestCase):

    #creates sample user and Stamp
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('student', 'student@unomaha.edu', 'Valid-Pass-834!')
        self.stamp = Stamp.objects.create(title='Team event', desc='Public desc', date='2026-11-01', time='12:00', location='Campus', max_participants=10, creator=self.user)

    #registers user and retrieves verification code
    def signup(self, client=None, username='new'):
        client = client or self.client
        response = client.post('/register/', dict(username=username, email=f'{username}@unomaha.edu', password1='Other-Pass-563!', password2='Other-Pass-563!'))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('_auth_user_id', client.session)
        self.assertEqual(mail.outbox[-1].to, [f'{username}@unomaha.edu'])
        return re.search(r'\b[0-9]{6}\b', mail.outbox[-1].body).group()

    #marks user email as verified
    def verify(self):
        EmailAddress.objects.update_or_create(user=self.user, email=self.user.email, defaults={'verified': True, 'primary': True})

    #checks signup verification and code reuse
    def test_signup_verification_and_single_use(self):
        code = self.signup()
        user = User.objects.get(username='new')
        self.assertTrue(user.check_password('Other-Pass-563!'))
        self.assertFalse(email_verified(user))
        self.assertContains(self.client.get('/verify/'), 'code')
        self.client.post('/verify/', {'code': code})
        self.assertTrue(email_verified(user))
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
        self.assertNotIn('account_email_verification_code', self.client.session)
        self.client.logout()
        self.client.post('/verify/', {'code': code})
        self.assertNotIn('_auth_user_id', self.client.session)

    #checks email restrictions and weak passwords
    def test_domain_duplicates_and_weak_password(self):
        self.signup()
        self.client.logout()

        for email in ['NEW@unomaha.edu', 'x@example.com', 'x@unomaha.edu.evil.test']:
            self.client.post('/register/', dict(username='other', email=email, password1='Other-Pass-563!', password2='Other-Pass-563!'))
            self.assertFalse(User.objects.filter(username='other').exists())

        self.client.post('/register/', dict(username='weak', email='weak@unomaha.edu', password1='123', password2='123'))
        self.assertFalse(User.objects.filter(username='weak').exists())

    #checks expired verification codes
    def test_expiration(self):
        code = self.signup()
        session = self.client.session
        session['account_email_verification_code']['at'] = time.time() - 601
        session.save()
        self.client.post('/verify/', {'code': code})
        self.assertFalse(email_verified(User.objects.get(username='new')))
        self.assertNotIn('_auth_user_id', self.client.session)

    #checks verification attempt limits
    def test_attempt_limit(self):
        code = self.signup()

        for _ in range(4):
            self.client.post('/verify/', {'code': '111111' if code != '111111' else '222222'})

        self.client.post('/verify/', {'action': 'resend'})
        self.assertEqual(self.client.session['account_email_verification_code']['failed_attempts'], 4)
        self.client.post('/verify/', {'code': '000000' if code != '000000' else '333333'})
        self.client.post('/verify/', {'code': code})
        self.assertFalse(email_verified(User.objects.get(username='new')))
        self.assertNotIn('account_email_verification_code', self.client.session)

    #checks resend waiting period
    def test_resend_waits_before_sending_again(self):
        self.signup()
        self.client.post('/verify/', {'action': 'resend'})
        self.assertEqual(len(mail.outbox), 1)

    #checks codes cannot verify another account
    def test_account_binding(self):
        code = self.signup()
        other = Client()
        self.signup(other, 'other')
        other.post('/verify/', {'code': code})
        self.assertFalse(email_verified(User.objects.get(username='other')))

    #checks login logout and inactive accounts
    def test_login_logout_and_inactive(self):
        self.client.post('/login/', {'login': 'student', 'password': 'Valid-Pass-834!'})
        self.assertNotIn('_auth_user_id', self.client.session)
        self.client.logout()
        self.verify()
        response = self.client.post('/login/', {'login': 'student', 'password': 'Valid-Pass-834!', 'next': 'https://evil.test'})
        self.assertRedirects(response, '/', fetch_redirect_response=False)
        self.client.get('/logout/')
        self.assertIn('_auth_user_id', self.client.session)
        self.client.post('/logout/')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.client.post('/login/', {'login': 'student', 'password': 'wrong'})
        self.assertNotIn('_auth_user_id', self.client.session)
        self.user.is_active = False
        self.user.save()
        self.client.post('/login/', {'login': 'student', 'password': 'Valid-Pass-834!'})
        self.assertNotIn('_auth_user_id', self.client.session)

    #checks protected pages and changed emails
    def test_protection_and_changed_email(self):
        paths = ['/create/', f'/stamps/{self.stamp.pk}/', f'/stamps/{self.stamp.pk}/join/']

        for path in paths:
            self.assertEqual(self.client.get(path).status_code, 302)
        self.client.force_login(self.user)

        for path in paths:
            method = self.client.post if path.endswith('join/') else self.client.get
            self.assertEqual(method(path).status_code, 403)
        self.verify()
        self.assertContains(self.client.get(paths[1]), 'Public desc')

        for email in ['changed@unomaha.edu', 'student@example.com']:
            self.user.email = email
            self.user.save()
            self.assertEqual(self.client.get('/create/').status_code, 403)

    # checks Stamp ownership, editing, cancellation, and deletion
    def test_owner_join_demo_and_edit_routes(self):
        self.verify()
        self.client.force_login(self.user)
        current_date = timezone.localdate()
        response = self.client.post('/create/', dict(
            title='New', category='study', desc='desc',
            date=(current_date + timedelta(days=2)).isoformat(),
            time='13:00', end_time='14:00',
            location='Criss Library', cost='0',
            max_participants='5', creator='999'
        ))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(Stamp.objects.get(title='New').creator, self.user)
        response = self.client.post(f'/stamps/{self.stamp.pk}/join/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(StampParticipation.objects.count(), 1)
        self.assertEqual(self.client.post(f'/stamps/{self.stamp.pk}/').status_code, 405)

        # Owner can access and edit their Stamp
        self.assertEqual(self.client.get(f'/stamps/{self.stamp.pk}/edit/').status_code, 200)

        current_date = timezone.localdate()
        response = self.client.post(f'/stamps/{self.stamp.pk}/edit/', {
            'title': 'Updated Team event',
            'category': 'study',
            'desc': 'Updated description',
            'date': (current_date + timedelta(days=3)).isoformat(),
            'time': '12:00',
            'end_time': '13:00',
            'location': 'Criss Library',
            'cost': '0',
            'max_participants': '10',
        })

        self.assertEqual(response.status_code, 302)
        self.stamp.refresh_from_db()
        self.assertEqual(self.stamp.title, 'Updated Team event')

        # Owner can cancel and reverse cancellation
        response = self.client.post(f'/stamps/{self.stamp.pk}/cancel/')
        self.assertEqual(response.status_code, 302)
        self.stamp.refresh_from_db()
        self.assertTrue(self.stamp.is_cancelled)
        self.client.post(f'/stamps/{self.stamp.pk}/cancel/')
        self.stamp.refresh_from_db()
        self.assertFalse(self.stamp.is_cancelled)

        # Another user cannot edit, cancel, or delete this Stamp
        other_user = User.objects.create_user(
            'otherstudent', 'other@unomaha.edu', 'Valid-Pass-834!'
        )

        self.client.force_login(other_user)
        for action in ['edit', 'cancel', 'delete']:
            response = self.client.post(f'/stamps/{self.stamp.pk}/{action}/')
            self.assertEqual(response.status_code, 404)

        self.stamp.refresh_from_db()
        self.assertEqual(self.stamp.title, 'Updated Team event')

        # Owner can delete their own Stamp
        self.client.force_login(self.user)
        disposable = Stamp.objects.create(
            title='Delete me',
            desc='Temporary event',
            date='2026-12-04',
            time='12:00',
            end_time='13:00',
            location='Criss Library',
            max_participants=5,
            creator=self.user,
        )

        response = self.client.post(f'/stamps/{disposable.pk}/delete/')
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Stamp.objects.filter(pk=disposable.pk).exists())

    #checks CSRF protection on forms
    def test_csrf(self):
        client = Client(enforce_csrf_checks=True)
        for path in ['/register/', '/login/', '/logout/', '/verify/', '/create/', f'/stamps/{self.stamp.pk}/join/']:
            self.assertEqual(client.post(path).status_code, 403)

    #checks email delivery failures
    def test_failed_delivery_does_not_verify_or_login(self):
        with patch('django.core.mail.message.EmailMultiAlternatives.send', side_effect=OSError('Test mail unavailable')):
            with self.assertRaises(OSError):
                self.signup()
        self.assertFalse(email_verified(User.objects.get(username='new')))
        self.assertNotIn('_auth_user_id', self.client.session)

class ParticipationTests(TestCase):
    def setUp(self):
        self.creator = self.create_verified_user('creator')
        self.student = self.create_verified_user('student')
        self.stamp = Stamp.objects.create(
            title='Study group',
            desc='Prepare for the midterm',
            date='2026-11-15',
            time='13:00',
            end_time='14:00',
            location='Criss Library',
            max_participants=2,
            creator=self.creator,
        )

    def create_verified_user(self, username):
        user = User.objects.create_user(
            username,
            f'{username}@unomaha.edu',
            'Valid-Pass-834!'
        )
        EmailAddress.objects.create(
            user=user,
            email=user.email,
            verified=True,
            primary=True,
        )
        return user

    def test_detail_displays_creator_and_available_join_action(self):
        self.client.force_login(self.student)
        response = self.client.get(f'/stamps/{self.stamp.pk}/')
        self.assertContains(response, self.creator.username)
        self.assertContains(response, 'Join Stamp')
        self.assertContains(response, '0 / 2')

    def test_join_adds_participant_and_duplicate_join_does_not(self):
        self.client.force_login(self.student)
        self.client.post(f'/stamps/{self.stamp.pk}/join/')
        self.client.post(f'/stamps/{self.stamp.pk}/join/')
        self.assertEqual(StampParticipation.objects.filter(stamp=self.stamp).count(), 1)
        self.stamp.refresh_from_db()
        self.assertEqual(self.stamp.num_participants, 1)
        response = self.client.get(f'/stamps/{self.stamp.pk}/')
        self.assertContains(response, 'You have joined this Stamp.')
        self.assertContains(response, 'Leave Stamp')
        self.assertNotContains(response, '>Join Stamp<', html=False)

    def test_full_stamp_rejects_additional_participant(self):
        first = self.create_verified_user('first')
        second = self.create_verified_user('second')
        third = self.create_verified_user('third')
        StampParticipation.objects.create(user=first, stamp=self.stamp)
        StampParticipation.objects.create(user=second, stamp=self.stamp)
        self.stamp.num_participants = 2
        self.stamp.save(update_fields=['num_participants'])
        self.client.force_login(third)
        response = self.client.post(f'/stamps/{self.stamp.pk}/join/')
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'Stamp is full', status_code=400)
        self.assertFalse(StampParticipation.objects.filter(user=third, stamp=self.stamp).exists())
        detail = self.client.get(f'/stamps/{self.stamp.pk}/')
        self.assertContains(detail, 'Stamp Full')
        self.assertContains(detail, '2 / 2')

    def test_leave_removes_participant_and_updates_count(self):
        StampParticipation.objects.create(user=self.student, stamp=self.stamp)
        self.stamp.num_participants = 1
        self.stamp.save(update_fields=['num_participants'])
        self.client.force_login(self.student)
        response = self.client.post(f'/stamps/{self.stamp.pk}/leave/')
        self.assertRedirects(
            response,
            f'/stamps/{self.stamp.pk}/',
            fetch_redirect_response=False
        )

        self.assertFalse(
            StampParticipation.objects.filter(user=self.student, stamp=self.stamp).exists())
        self.stamp.refresh_from_db()
        self.assertEqual(self.stamp.num_participants, 0)
#tests home feed behavior
class HomeFeedTests(TestCase):

    #creates sample user and Stamp
    def setUp(self):
        current_date = timezone.localdate()
        self.user = User.objects.create_user('student', 'student@unomaha.edu')
        self.stamp = Stamp.objects.create(title='Campus meetup', desc='Event text',
            date=current_date + timedelta(days=2), time='12:00', location='Library',
            max_participants=10, num_participants=9, creator=self.user)

    #verifies email and signs in user
    def verified_login(self):
        EmailAddress.objects.create(user=self.user, email=self.user.email,
            verified=True, primary=True)
        self.client.force_login(self.user)

    #checks access for anonymous visitors
    def test_anonymous(self):
        response = self.client.get('/')
        self.assertContains(response, 'Welcome to The Stampede')
        self.assertNotContains(response, self.stamp.title)
        self.assertContains(response, reverse('login'))
        self.assertContains(response, reverse('register'))

    #checks access for unverified users
    def test_unverified(self):
        self.client.force_login(self.user)
        response = self.client.get('/')
        self.assertContains(response, 'Access pending')
        self.assertNotContains(response, self.stamp.title)

    #checks participant counts links and styling
    def test_verified_counts_links_and_css(self):
        self.verified_login()
        StampParticipation.objects.create(user=self.user, stamp=self.stamp)
        response = self.client.get('/')
        self.assertContains(response, '1 / 10 participants')
        self.assertContains(response, reverse('stamp_detail', args=[self.stamp.pk]))
        self.assertContains(response, reverse('create'))
        self.assertContains(response, 'csrfmiddlewaretoken')
        self.assertTrue(finders.find('stamps/styles.css'))

    #checks ordering and missing creators
    def test_order_and_null_creator(self):
        self.verified_login()
        current_date = timezone.localdate()
        early = Stamp.objects.create(title='Early', desc='', date=current_date + timedelta(days=1),
            time='16:00', location='Campus', max_participants=5)
        morning = Stamp.objects.create(title='Morning', desc='', date=current_date + timedelta(days=2),
            time='08:00', location='Campus', max_participants=5)
        tie = Stamp.objects.create(title='Tie', desc='', date=self.stamp.date,
            time=self.stamp.time, location='Campus', max_participants=5)
        response = self.client.get('/')
        self.assertEqual(list(response.context['stamps']), [early, morning, self.stamp, tie])
        self.assertContains(response, 'Unassigned')

    #checks empty feed message
    def test_empty(self):
        self.verified_login()
        Stamp.objects.all().delete()
        self.assertContains(self.client.get('/'), 'No Stamps yet')

    #checks access after email changes
    def test_changed_email(self):
        self.verified_login()
        for email in ['changed@unomaha.edu', 'student@example.com']:
            self.user.email = email
            self.user.save()
            self.assertNotContains(self.client.get('/'), self.stamp.title)

    #checks access for inactive users
    def test_inactive(self):
        self.verified_login()
        self.user.is_active = False
        self.user.save()
        self.assertNotContains(self.client.get('/'), self.stamp.title)

    #checks escaping and read only behavior
    def test_escaping_and_read_only(self):
        self.verified_login()
        self.stamp.title = '<script>alert(1)</script>'
        self.stamp.save()
        response = self.client.get('/')
        self.assertContains(response, '&lt;script&gt;')
        self.assertNotContains(response, '<script>')
        self.assertEqual(self.client.post('/').status_code, 405)
        self.assertEqual(Stamp.objects.count(), 1)
        self.assertEqual(StampParticipation.objects.count(), 0)
class SearchTests(TestCase):
    def setUp(self):
        # Search requires a signed-in student and a verified email.
        self.user = User.objects.create_user('student', 'student@unomaha.edu')
        EmailAddress.objects.create(
            user=self.user, email=self.user.email, verified=True, primary=True,
        )
        self.client.force_login(self.user)

        # Free study event with open spaces.
        self.study = Stamp.objects.create(
            title='Biology review', desc='Exam practice', category='study',
            date='2027-01-10', time='12:00', location='Criss Library',
            cost=0, max_participants=2, creator=self.user,
            # Deliberately stale: availability must use actual participation.
            num_participants=99,
        )

        # Paid social event with spaces filled.
        self.social = Stamp.objects.create(
            title='Game night', desc='Meet classmates', category='social',
            date='2027-01-11', time='18:00', location='Student Center',
            cost='5.50', max_participants=2, creator=self.user,
        )
        other = User.objects.create_user('other', 'other@unomaha.edu')
        StampParticipation.objects.create(user=self.user, stamp=self.social)
        StampParticipation.objects.create(user=other, stamp=self.social)

    def check_results(self, filters, expected):
        # Request page and compare it with the expected list.
        response = self.client.get('/', filters)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['stamps']), expected)

    def test_keyword_search(self):
        self.check_results({'q': 'BIOLOGY'}, [self.study])
        self.check_results({'q': 'practice'}, [self.study])

    def test_search_filters(self):
        self.check_results({'category': 'study'}, [self.study])
        self.check_results({'date': '2027-01-10'}, [self.study])
        self.check_results({'location': 'LIBRARY'}, [self.study])
        self.check_results({'max_cost': '0'}, [self.study])
        self.check_results({'max_cost': '5.50'}, [self.study, self.social])
        self.check_results({'available_only': 'on'}, [self.study])

    def test_combined_filters(self):
        self.check_results({'q': 'Biology', 'category': 'study'}, [self.study])
        self.check_results({'q': 'Biology', 'category': 'social'}, [])

    def test_invalid_search(self):
        response = self.client.get('/', {'max_cost': 'abc'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['search_form'].errors)
        self.assertEqual(list(response.context['stamps']), [])

    def test_search_requires_verified_login(self):
        self.client.logout()
        self.check_results({'q': 'Biology'}, [])
        self.client.force_login(self.user)
        EmailAddress.objects.filter(user=self.user).update(verified=False)
        self.check_results({'q': 'Biology'}, [])

    def test_create_saves_category(self):
        response = self.client.post('/create/', {
            'title': 'New Stamp', 'desc': 'Study together', 'category': 'study',
            'date': '2027-01-12', 'time': '12:00', 'end_time': '13:00',
            'location': 'Criss Library', 'cost': '0', 'max_participants': '5',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Stamp.objects.get(title='New Stamp').category, 'study')
