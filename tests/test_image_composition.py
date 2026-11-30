import hashlib
from image_service import ImageService,PERSON_ACTIVITIES,OBJECT_SCENES


def test_all_people_use_complete_figures_and_matching_gender(tmp_path):
    for gender,word in [('male','adult man'),('female','adult woman')]:
        service=ImageService(tmp_path/gender,gender=gender)
        for category in PERSON_ACTIVITIES-{'warm_shower'}:
            prompt=service.build_prompt(category)
            assert 'head to toes' in prompt and 'two connected arms' in prompt and 'two connected legs' in prompt
            assert '10 percent margin' in prompt and 'No close-ups' in prompt
            assert ('adult men' if gender=='male' else 'adult women') in prompt if category=='friendly_chat' else word in prompt
            assert 'a close view of' not in prompt
        service.pool.shutdown(wait=True)


def test_neutral_scenes_do_not_request_human_body_then_remove_head(tmp_path):
    service=ImageService(tmp_path,gender='neutral')
    assert PERSON_ACTIVITIES.issubset(OBJECT_SCENES)
    for category in PERSON_ACTIVITIES:
        prompt=service.build_prompt(category)
        assert 'object-only' in prompt and 'hollow clothing' in prompt and 'headless person' in prompt
        assert 'a person in loose home clothes' not in prompt and 'hands holding' not in prompt
    assert 'empty wooden chair' in service.build_prompt('shoulder_roll')
    assert 'object-only' in ImageService(tmp_path/'shower',gender='female').build_prompt('warm_shower')
    service.pool.shutdown(wait=True)


def test_bad_human_cache_is_invalidated_but_safe_object_art_is_reused(tmp_path):
    service=ImageService(tmp_path,gender='female')
    old=hashlib.sha256((service.model+':warm-activity-v1:female').encode()).hexdigest()[:16]
    (tmp_path/(old+'-shoulder_roll.image')).write_bytes(b'old')
    assert service.path('shoulder_roll','image').name!=old+'-shoulder_roll.image'
    assert service._read('shoulder_roll')['status']=='idle'
    assert service.cache_version('music')==hashlib.sha256((service.model+':warm-activity-v1').encode()).hexdigest()[:16]
    service.path('shoulder_roll','image').write_bytes(b'new')
    assert '&v='+service.cache_version('shoulder_roll') in service._read('shoulder_roll')['url']
    service.pool.shutdown(wait=True)
