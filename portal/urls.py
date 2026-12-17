from django.urls import path

from . import views

urlpatterns = [
    path("", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("profile/picture/", views.profile_picture, name="profile-picture"),
    path("profile/", views.profile, name="profile"),
    path("grades/", views.grades, name="grades"),
    path("account/", views.account, name="account"),
    path("schedule/", views.schedule, name="schedule"),
    path("enrollment/", views.enrollment_page, name="enrollment"),
    path("enrollment/add/<int:section_id>/", views.add_enrollment_subject, name="enrollment-add"),
    path("enrollment/remove/<int:item_id>/", views.remove_enrollment_subject, name="enrollment-remove"),
    path("enrollment/assess/", views.assess_enrollment, name="enrollment-assess"),
    path("enrollment/pay/", views.pay_enrollment_fee, name="enrollment-pay"),
    path("curriculum/", views.curriculum, name="curriculum"),
    path("faculty-evaluation/", views.faculty_evaluation, name="faculty-evaluation"),
    path("announcements/", views.announcements, name="announcements"),
    path("notifications/", views.notifications, name="notifications"),
    path("notifications/<int:notification_id>/read/", views.mark_notification_read, name="notification-read"),
    path("study-load/", views.study_load, name="study-load"),
    path("statement/", views.statement, name="statement"),
    path("faculty/classes/", views.faculty_classes, name="faculty-classes"),
    path("faculty/grades/<int:item_id>/", views.update_grade, name="grade-update"),
]
