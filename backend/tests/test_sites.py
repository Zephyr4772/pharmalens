"""Address parsing used to place records on manufacturing sites. Each case is a mistake the linker once made."""
from pharmalens.linking.sites import district, locality, pin_of, state_of, unit_of


def test_pin_found_in_a_plain_address():
    assert pin_of("Plot No. 12, MIDC Tarapur, Boisar, Maharashtra 401506") == "401506"


def test_pin_with_a_space_in_the_middle():
    assert pin_of("Survey No 135, Pune, Maharashtra 411 019") == "411019"


def test_door_numbers_are_not_a_pin():
    # "4-1-424-426" has PIN-shaped runs, but none fits Telangana (50xxxx)
    assert pin_of("4-1-424-426 Bank Street, Hyderabad, Telangana") is None


def test_pin_must_fit_the_named_state():
    # a survey number (123456 would be Uttar Pradesh) is skipped for the Gujarat PIN
    assert pin_of("Survey No. 123456, Village Moraiya, Ahmedabad, Gujarat 382213") == "382213"


def test_last_matching_pin_wins_without_a_state():
    assert pin_of("Unit 2, 500032 and 500081") == "500081"


def test_state_names():
    assert state_of("Halol, Panchmahal, Gujarat India") == "gujarat"
    assert state_of("Baddi, Distt. Solan, Himachal Pradesh") == "himachal pradesh"
    assert state_of("Plot 5, Industrial Area") is None


def test_district_before_the_state():
    assert district("Plot 1, GIDC, Vadodara, Gujarat INDIA") == "vadodara"


def test_district_from_a_district_label():
    assert district("Village Thana, District Solan, Himachal Pradesh") == "solan"


def test_locality_drops_numbers_and_generic_words():
    words = locality("Plot No. 12, MIDC Industrial Estate, Tarapur, Boisar")
    assert {"tarapur", "boisar"} <= words
    assert not {"plot", "industrial", "estate", "12"} & words


def test_unit_labels():
    assert unit_of("Sun Pharma Unit-II, Halol") == "Unit II"
    assert unit_of("Lupin Ltd Unit 3 Pithampur") == "Unit 3"
    assert unit_of("Cipla Ltd, Goa") is None
