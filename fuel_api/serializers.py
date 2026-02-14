from rest_framework import serializers

class RouteRequestSerializer(serializers.Serializer):
    start_location = serializers.CharField(required=True)
    finish_location = serializers.CharField(required=True)
    range_miles = serializers.FloatField(required=False, default=500.0)
    mpg = serializers.FloatField(required=False, default=10.0)
    fuel_capacity = serializers.FloatField(required=False, default=500.0) # Assuming range = capacity usually, but allow override

    def validate(self, data):
        if data['range_miles'] <= 0:
            raise serializers.ValidationError("Range must be positive.")
        if data['mpg'] <= 0:
            raise serializers.ValidationError("MPG must be positive.")
        return data
