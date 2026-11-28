from agent.live_duplicates import normalized_destination,find_exact_duplicates

def test_exact_url_pairs_and_tracking_parameters():
    cards=[
      {"id":"L1","hrefs":[{"href":"https://www.google.com/evaluation/url?q=https%3A%2F%2Fwww.youtube.com%2Fshorts%2Ftest123"}]},
      {"id":"R3","hrefs":[{"href":"https://youtube.com/shorts/test123?utm_source=search"}]},
      {"id":"L2","hrefs":[{"href":"https://www.facebook.com/whitefaceford/posts/story/12345/"}]},
      {"id":"R4","hrefs":[{"href":"https://facebook.com/whitefaceford/posts/story/12345/?fbclid=test"}]},
      {"id":"R5","hrefs":[{"href":"https://youtube.com/watch?v=different"}]},
    ]
    pairs=find_exact_duplicates(cards)
    assert ["L1","R3"] in pairs
    assert ["L2","R4"] in pairs
    assert ["R5"] not in pairs

def test_normalization_preserves_distinct_pages():
    assert normalized_destination("https://youtube.com/shorts/abc")=="youtube.com/video/abc"
    assert normalized_destination("https://www.youtube.com/watch?v=abc")=="youtube.com/video/abc"
    assert normalized_destination("file:///etc/passwd") is None
    assert find_exact_duplicates([])==[]
